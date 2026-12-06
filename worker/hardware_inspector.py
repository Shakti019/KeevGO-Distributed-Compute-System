"""Deep Hardware Inspection & Interactive Control Engine for KeevGO Worker Nodes.

Supports Windows and Linux with psutil primary + stdlib/WMI/nvidia-smi/sysfs fallbacks.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import shutil
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional

_SLOW_CACHE: Dict[str, tuple[float, Any]] = {}
_SLOW_CACHE_INFLIGHT: set[str] = set()
_SLOW_CACHE_LOCK = threading.Lock()
_CPU_PRIMED = False


def _cached_call(key: str, ttl_s: float, fn: Any) -> Any:
    now = time.monotonic()
    with _SLOW_CACHE_LOCK:
        entry = _SLOW_CACHE.get(key)
        if entry is not None:
            if (now - entry[0]) < ttl_s:
                return entry[1]
            # Stale-while-revalidate: return cached value immediately & refresh in background
            if key not in _SLOW_CACHE_INFLIGHT:
                _SLOW_CACHE_INFLIGHT.add(key)

                def _bg_refresh() -> None:
                    try:
                        fresh = fn()
                        with _SLOW_CACHE_LOCK:
                            _SLOW_CACHE[key] = (time.monotonic(), fresh)
                    finally:
                        with _SLOW_CACHE_LOCK:
                            _SLOW_CACHE_INFLIGHT.discard(key)

                threading.Thread(target=_bg_refresh, daemon=True).start()
            return entry[1]
    val = fn()
    with _SLOW_CACHE_LOCK:
        _SLOW_CACHE[key] = (time.monotonic(), val)
    return val


def invalidate_hardware_cache() -> None:
    with _SLOW_CACHE_LOCK:
        _SLOW_CACHE.clear()


def _run_cmd_full(cmd: List[str], timeout: int = 5) -> tuple[int, str, str]:
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        return res.returncode, res.stdout.strip(), res.stderr.strip()
    except Exception as exc:
        return 1, "", str(exc)


def _run_cmd(cmd: List[str], timeout: int = 4) -> str:
    rc, out, _ = _run_cmd_full(cmd, timeout=timeout)
    return out if rc == 0 else ""


def _run_powershell_full(script: str, timeout: int = 6) -> tuple[int, str, str]:
    if os.name != "nt":
        return 1, "", "Not Windows"
    return _run_cmd_full(["powershell", "-NoProfile", "-Command", script], timeout=timeout)


def _run_powershell(script: str, timeout: int = 5) -> str:
    rc, out, _ = _run_powershell_full(script, timeout=timeout)
    return out if rc == 0 else ""


def _detect_is_admin() -> bool:
    try:
        if os.name == "nt":
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0  # type: ignore[attr-defined]
    except Exception:
        return False


def _collect_gpus() -> List[Dict[str, Any]]:
    gpus: List[Dict[str, Any]] = []
    if shutil.which("nvidia-smi"):
        out = _run_cmd([
            "nvidia-smi",
            "--query-gpu=index,name,memory.used,memory.total,utilization.gpu,utilization.memory,temperature.gpu,power.draw,power.limit,fan.speed,clocks.gr,clocks.mem,pstate,pcie.link.gen.current,pcie.link.width.current,power.min_limit,power.max_limit",
            "--format=csv,noheader,nounits",
        ])
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 7:
                continue
            def _f(idx: int, default: float = 0.0) -> float:
                try:
                    val = parts[idx]
                    return default if val in ("", "[N/A]", "N/A") else float(val)
                except Exception:
                    return default

            gpus.append({
                "index": int(_f(0, len(gpus))),
                "name": parts[1],
                "vram_used_mb": _f(2),
                "vram_total_mb": _f(3),
                "util_percent": _f(4),
                "mem_util_percent": _f(5),
                "temp_c": _f(6),
                "power_w": _f(7) if len(parts) > 7 else 0.0,
                "power_limit_w": _f(8) if len(parts) > 8 else 0.0,
                "fan_percent": _f(9) if len(parts) > 9 else 0.0,
                "clock_mhz": _f(10) if len(parts) > 10 else 0.0,
                "mem_clock_mhz": _f(11) if len(parts) > 11 else 0.0,
                "pstate": parts[12] if len(parts) > 12 else "",
                "pcie_gen": int(_f(13)) if len(parts) > 13 else 0,
                "pcie_width": int(_f(14)) if len(parts) > 14 else 0,
                "power_min_w": _f(15) if len(parts) > 15 else 0.0,
                "power_max_w": _f(16) if len(parts) > 16 else 0.0,
                "vendor": "nvidia",
            })
    if not gpus and os.name == "nt":
        raw = _cached_call(
            "wmi_gpu_raw",
            60.0,
            lambda: _run_powershell(
                "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM | ConvertTo-Json -Compress"
            ),
        )
        if raw:
            try:
                parsed = json.loads(raw)
                items = parsed if isinstance(parsed, list) else [parsed]
                for i, item in enumerate(items):
                    ram_bytes = float(item.get("AdapterRAM") or 0)
                    gpus.append({
                        "index": i,
                        "name": str(item.get("Name") or "Display Adapter"),
                        "vram_used_mb": 0.0,
                        "vram_total_mb": round(ram_bytes / (1024 * 1024), 1) if ram_bytes > 0 else 0.0,
                        "util_percent": 0.0,
                        "mem_util_percent": 0.0,
                        "temp_c": 0.0,
                        "power_w": 0.0,
                        "power_limit_w": 0.0,
                        "fan_percent": 0.0,
                        "vendor": "wmi",
                    })
            except Exception:
                pass
    return gpus


def _collect_display_brightness() -> Dict[str, Any]:
    if os.name == "nt":
        out = _run_powershell(
            "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness"
        )
        if out.isdigit():
            return {"supported": True, "brightness_percent": int(out)}
    elif shutil.which("brightnessctl"):
        cur = _run_cmd(["brightnessctl", "get"])
        mx = _run_cmd(["brightnessctl", "max"])
        if cur.isdigit() and mx.isdigit() and int(mx) > 0:
            return {"supported": True, "brightness_percent": round(int(cur) * 100 / int(mx))}
    return {"supported": False, "brightness_percent": None}


def _collect_power_plan() -> str:
    if os.name == "nt":
        out = _run_cmd(["powercfg", "/getactivescheme"])
        low = out.lower()
        if "high performance" in low or "8c5e7fda" in low:
            return "high_performance"
        if "power saver" in low or "a1841308" in low:
            return "power_saver"
        return "balanced"
    gov_path = "/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"
    if os.path.isfile(gov_path):
        try:
            with open(gov_path, "r", encoding="utf-8") as f:
                g = f.read().strip().lower()
            if "performance" in g:
                return "high_performance"
            if "powersave" in g:
                return "power_saver"
        except Exception:
            pass
    return "balanced"


def _collect_usb_devices() -> List[Dict[str, str]]:
    devices: List[Dict[str, str]] = []
    if os.name == "nt":
        raw = _run_powershell(
            "Get-PnpDevice -PresentOnly | Where-Object { $_.Class -in @('USB','HIDClass','AudioEndpoint','Camera','Bluetooth') } "
            "| Select-Object -First 14 FriendlyName,Class,Status | ConvertTo-Json -Compress"
        )
        if raw:
            try:
                parsed = json.loads(raw)
                items = parsed if isinstance(parsed, list) else [parsed]
                for it in items:
                    name = str(it.get("FriendlyName") or "").strip()
                    if name:
                        devices.append({
                            "name": name,
                            "category": str(it.get("Class") or "USB"),
                            "status": str(it.get("Status") or "OK"),
                        })
            except Exception:
                pass
    elif shutil.which("lsusb"):
        out = _run_cmd(["lsusb"])
        for line in out.splitlines()[:14]:
            devices.append({"name": line.strip(), "category": "USB", "status": "OK"})
    return devices


def _collect_per_core_mhz(psutil_mod, logical_cores: int) -> List[float]:
    if psutil_mod:
        try:
            freqs = psutil_mod.cpu_freq(percpu=True)
            if freqs and len(freqs) > 1:
                return [round(float(f.current), 0) for f in freqs[:logical_cores]]
        except Exception:
            pass
    if os.name != "nt":
        vals: List[float] = []
        for idx in range(logical_cores):
            p = f"/sys/devices/system/cpu/cpu{idx}/cpufreq/scaling_cur_freq"
            if os.path.isfile(p):
                try:
                    with open(p, "r", encoding="utf-8") as fh:
                        vals.append(round(float(fh.read().strip()) / 1000.0, 0))
                except Exception:
                    pass
        if vals:
            return vals
    return []


def _collect_windows_thermals() -> tuple[List[Dict[str, Any]], Optional[float]]:
    temps: List[Dict[str, Any]] = []
    pkg_power: Optional[float] = None
    if os.name != "nt":
        return temps, pkg_power
    raw = _run_powershell(
        "$res = @{ temps = @(); power = $null }; "
        "try { "
        "  $tz = Get-CimInstance -Namespace root/WMI -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop; "
        "  foreach ($z in $tz) { $c = [math]::Round(($z.CurrentTemperature / 10) - 273.15, 1); if ($c -gt 0 -and $c -lt 130) { $res.temps += @{ label = $z.InstanceName; current_c = $c } } } "
        "} catch {}; "
        "foreach ($ns in @('root/LibreHardwareMonitor','root/OpenHardwareMonitor')) { "
        "  try { "
        "    $s = Get-CimInstance -Namespace $ns -ClassName Sensor -ErrorAction Stop; "
        "    foreach ($x in $s) { "
        "      if ($x.SensorType -eq 'Temperature' -and $x.Name -match 'Package|Core|Tctl|Tdie') { $res.temps += @{ label = $x.Name; current_c = [math]::Round([double]$x.Value, 1) } } "
        "      if ($x.SensorType -eq 'Power' -and $x.Name -match 'Package') { $res.power = [math]::Round([double]$x.Value, 1) } "
        "    } "
        "  } catch {} "
        "}; "
        "$res | ConvertTo-Json -Compress"
    )
    if raw:
        try:
            parsed = json.loads(raw)
            for t in parsed.get("temps") or []:
                if isinstance(t, dict) and t.get("current_c") is not None:
                    temps.append({
                        "label": str(t.get("label") or "Thermal Zone")[:40],
                        "current_c": float(t["current_c"]),
                    })
            if parsed.get("power") is not None:
                pkg_power = float(parsed["power"])
        except Exception:
            pass
    return temps[:6], pkg_power


def _collect_cpu_boost_and_cap() -> Dict[str, Any]:
    info: Dict[str, Any] = {"boost_mode": "enabled", "max_throttle_pct": 100}
    if os.name != "nt":
        return info
    out = _run_cmd(["powercfg", "/q", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE"], timeout=3)
    if out:
        for line in out.splitlines():
            if "Current AC Power Setting Index:" in line:
                try:
                    idx = int(line.split(":")[-1].strip(), 16)
                    mode_map = {0: "disabled", 1: "enabled", 2: "aggressive", 3: "efficient"}
                    info["boost_mode"] = mode_map.get(idx, "enabled")
                except Exception:
                    pass
    out2 = _run_cmd(["powercfg", "/q", "SCHEME_CURRENT", "SUB_PROCESSOR", "PROCTHROTTLEMAX"], timeout=3)
    if out2:
        for line in out2.splitlines():
            if "Current AC Power Setting Index:" in line:
                try:
                    info["max_throttle_pct"] = int(line.split(":")[-1].strip(), 16)
                except Exception:
                    pass
    return info


def collect_hardware_snapshot(workspace_root: str = "") -> Dict[str, Any]:
    """Collect deep real-time hardware, sensor, storage, network, and process telemetry."""
    psutil = None
    try:
        import psutil as _ps  # type: ignore
        psutil = _ps
    except Exception:
        psutil = None

    boot_ts = psutil.boot_time() if psutil else time.time()
    uptime_sec = max(0, int(time.time() - boot_ts))

    # CPU (non-blocking delta after one-time primer)
    global _CPU_PRIMED
    logical_cores = os.cpu_count() or 2
    physical_cores = (psutil.cpu_count(logical=False) or logical_cores) if psutil else logical_cores
    if psutil:
        if not _CPU_PRIMED:
            psutil.cpu_percent(interval=None, percpu=True)
            time.sleep(0.08)
            _CPU_PRIMED = True
        per_core = psutil.cpu_percent(interval=None, percpu=True)
    else:
        per_core = [0.0] * logical_cores
    total_cpu = round(sum(per_core) / max(1, len(per_core)), 1)
    freq = psutil.cpu_freq() if psutil else None
    load_avg = list(os.getloadavg()) if hasattr(os, "getloadavg") else [0.0, 0.0, 0.0]

    # Memory
    if psutil:
        vm = psutil.virtual_memory()
        sm = psutil.swap_memory()
        mem_total = round(vm.total / (1024 ** 3), 2)
        mem_used = round(vm.used / (1024 ** 3), 2)
        mem_avail = round(vm.available / (1024 ** 3), 2)
        mem_cached = round(getattr(vm, "cached", max(0, vm.total - vm.used - vm.available)) / (1024 ** 3), 2)
        mem_pct = float(vm.percent)
        swap_total = round(sm.total / (1024 ** 3), 2)
        swap_used = round(sm.used / (1024 ** 3), 2)
        swap_pct = float(sm.percent)
    else:
        mem_total = mem_used = mem_avail = mem_cached = mem_pct = 0.0
        swap_total = swap_used = swap_pct = 0.0

    # Disks
    disks: List[Dict[str, Any]] = []
    if psutil:
        for part in psutil.disk_partitions(all=False):
            try:
                usage = psutil.disk_usage(part.mountpoint)
                disks.append({
                    "device": part.device,
                    "mountpoint": part.mountpoint,
                    "fstype": part.fstype,
                    "total_gb": round(usage.total / (1024 ** 3), 2),
                    "used_gb": round(usage.used / (1024 ** 3), 2),
                    "free_gb": round(usage.free / (1024 ** 3), 2),
                    "percent": float(usage.percent),
                })
            except Exception:
                continue
    else:
        usage = shutil.disk_usage(os.getcwd())
        disks.append({
            "device": "root",
            "mountpoint": os.getcwd(),
            "fstype": "unknown",
            "total_gb": round(usage.total / (1024 ** 3), 2),
            "used_gb": round(usage.used / (1024 ** 3), 2),
            "free_gb": round(usage.free / (1024 ** 3), 2),
            "percent": round(usage.used * 100.0 / max(1, usage.total), 1),
        })

    # Sensors (Temps, Fans, Battery)
    temps: List[Dict[str, Any]] = []
    fans: List[Dict[str, Any]] = []
    battery_info: Dict[str, Any] = {"present": False, "percent": None, "plugged": None, "secs_left": None}
    if psutil:
        if hasattr(psutil, "sensors_temperatures"):
            try:
                for chip, entries in (psutil.sensors_temperatures() or {}).items():
                    for ent in entries[:4]:
                        temps.append({
                            "label": f"{chip} {ent.label}".strip(),
                            "current_c": round(float(ent.current), 1),
                        })
            except Exception:
                pass
        if hasattr(psutil, "sensors_fans"):
            try:
                for chip, entries in (psutil.sensors_fans() or {}).items():
                    for ent in entries[:4]:
                        fans.append({
                            "label": f"{chip} {ent.label}".strip(),
                            "rpm": int(ent.current),
                        })
            except Exception:
                pass
        if hasattr(psutil, "sensors_battery"):
            try:
                bat = psutil.sensors_battery()
                if bat is not None:
                    battery_info = {
                        "present": True,
                        "percent": round(float(bat.percent), 1),
                        "plugged": bool(bat.power_plugged),
                        "secs_left": int(bat.secsleft) if bat.secsleft and bat.secsleft > 0 else None,
                    }
            except Exception:
                pass

    # Network interfaces
    nics: List[Dict[str, Any]] = []
    if psutil:
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        io_counters = psutil.net_io_counters(pernic=True)
        for name, addr_list in addrs.items():
            st = stats.get(name)
            if not st:
                continue
            ipv4 = ""
            mac = ""
            for a in addr_list:
                fam = str(getattr(a, "family", ""))
                if "AF_INET" in fam and "6" not in fam and not ipv4:
                    ipv4 = a.address
                elif "AF_LINK" in fam or "AF_PACKET" in fam:
                    mac = a.address
            if not ipv4 and not st.isup:
                continue
            io = io_counters.get(name)
            nics.append({
                "name": name,
                "is_up": bool(st.isup),
                "speed_mbps": int(st.speed or 0),
                "ipv4": ipv4,
                "mac": mac,
                "bytes_sent_mb": round((io.bytes_sent / (1024 * 1024)), 2) if io else 0.0,
                "bytes_recv_mb": round((io.bytes_recv / (1024 * 1024)), 2) if io else 0.0,
            })

    # Top processes (cached 6s to avoid per-poll Win32 process_iter overhead)
    def _collect_top_procs() -> List[Dict[str, Any]]:
        if not psutil:
            return []
        procs = []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info", "status"]):
            try:
                info = p.info
                mem_mb = round((info["memory_info"].rss / (1024 * 1024)), 1) if info.get("memory_info") else 0.0
                procs.append({
                    "pid": int(info["pid"]),
                    "name": str(info.get("name") or "proc"),
                    "cpu_percent": round(float(info.get("cpu_percent") or 0.0), 1),
                    "memory_mb": mem_mb,
                    "status": str(info.get("status") or "running"),
                })
            except Exception:
                continue
        procs.sort(key=lambda x: (x["memory_mb"], x["cpu_percent"]), reverse=True)
        return procs[:18]

    top_processes: List[Dict[str, Any]] = _cached_call("top_processes", 6.0, _collect_top_procs)

    gpus = _collect_gpus()
    display = _cached_call("display_brightness", 25.0, _collect_display_brightness)
    is_admin = _detect_is_admin()
    per_core_mhz = _collect_per_core_mhz(psutil, logical_cores)
    pkg_power_w: Optional[float] = None
    if os.name == "nt" and not temps:
        win_temps, pkg_power_w = _cached_call("win_thermals", 12.0, _collect_windows_thermals)
        temps.extend(win_temps)

    max_temp_c: Optional[float] = None
    all_t = [t["current_c"] for t in temps if t.get("current_c")] + [
        g["temp_c"] for g in gpus if g.get("temp_c")
    ]
    if all_t:
        max_temp_c = max(all_t)

    try:
        try:
            from compute_guard import check_execution_allowed, get_compute_policy  # type: ignore
        except Exception:
            from worker.compute_guard import check_execution_allowed, get_compute_policy
        apps_root = os.path.join(os.path.dirname(workspace_root), ".shac_apps") if workspace_root else ""
        compute_policy = get_compute_policy(apps_root)
        exec_allowed, exec_reason = check_execution_allowed(apps_root, current_temp_c=max_temp_c)
        has_guard = True
    except Exception:
        compute_policy = {}
        exec_allowed, exec_reason = True, ""
        has_guard = False

    boost_cap = _cached_call("boost_cap", 25.0, _collect_cpu_boost_and_cap)
    power_plan = _cached_call("power_plan", 25.0, _collect_power_plan)
    usb_devices = _cached_call("usb_devices", 45.0, _collect_usb_devices)

    return {
        "ts": round(time.time(), 2),
        "system": {
            "hostname": platform.node(),
            "os": platform.system(),
            "release": platform.release(),
            "arch": platform.machine(),
            "processor": platform.processor() or platform.machine(),
            "uptime_sec": uptime_sec,
            "is_admin": is_admin,
        },
        "cpu": {
            "physical_cores": physical_cores,
            "logical_cores": logical_cores,
            "total_percent": total_cpu,
            "per_core": [round(float(c), 1) for c in per_core],
            "per_core_mhz": per_core_mhz,
            "freq_mhz": round(float(freq.current), 0) if freq else 0.0,
            "max_freq_mhz": round(float(freq.max), 0) if freq else 0.0,
            "package_power_w": pkg_power_w,
            "boost_mode": boost_cap.get("boost_mode", "enabled"),
            "max_throttle_pct": boost_cap.get("max_throttle_pct", 100),
            "load_avg": [round(float(x), 2) for x in load_avg],
            "power_plan": power_plan,
        },
        "memory": {
            "total_gb": mem_total,
            "used_gb": mem_used,
            "available_gb": mem_avail,
            "cached_gb": mem_cached,
            "percent": mem_pct,
            "swap_total_gb": swap_total,
            "swap_used_gb": swap_used,
            "swap_percent": swap_pct,
        },
        "gpus": gpus,
        "disks": disks,
        "sensors": {
            "temps": temps,
            "fans": fans,
            "battery": battery_info,
        },
        "network": nics[:8],
        "display": display,
        "usb_devices": usb_devices,
        "top_processes": top_processes,
        "compute_policy": compute_policy,
        "execution_status": {
            "allowed": exec_allowed,
            "reason": exec_reason,
        },
        "capabilities": {
            "can_brightness": bool(display.get("supported")),
            "can_power_plan": True,
            "can_gpu_limit": any(g.get("vendor") == "nvidia" for g in gpus) and is_admin,
            "can_fan_control": False,
            "has_battery": bool(battery_info.get("present")),
            "has_per_core_mhz": bool(per_core_mhz),
            "has_temp_sensors": bool(temps) or any(bool(g.get("temp_c")) for g in gpus),
            "has_compute_guard": has_guard,
            "is_admin": is_admin,
            "workspace_root": workspace_root,
        },
    }


def execute_hardware_control(command: str, params: Dict[str, Any], workspace_root: str = "") -> Dict[str, Any]:
    """Execute a real hardware/OS control action on the worker node."""
    invalidate_hardware_cache()
    cmd = str(command or "").strip().lower()

    if cmd == "kill_process":
        pid = int(params.get("pid", 0))
        if pid <= 0:
            return {"ok": False, "error": "Invalid PID"}
        try:
            import psutil  # type: ignore
            psutil.Process(pid).terminate()
            return {"ok": True, "message": f"Terminated PID {pid}"}
        except Exception as exc:
            if os.name == "nt":
                rc, out, err = _run_cmd_full(["taskkill", "/PID", str(pid), "/F"])
                return {"ok": rc == 0, "message": out or f"Killed PID {pid}", "error": err}
            return {"ok": False, "error": str(exc)}

    if cmd == "set_process_priority":
        pid = int(params.get("pid", 0))
        level = str(params.get("priority", "normal")).lower()
        try:
            import psutil  # type: ignore
            p = psutil.Process(pid)
            if os.name == "nt":
                mapping = {
                    "low": psutil.BELOW_NORMAL_PRIORITY_CLASS,
                    "normal": psutil.NORMAL_PRIORITY_CLASS,
                    "high": psutil.HIGH_PRIORITY_CLASS,
                }
                p.nice(mapping.get(level, psutil.NORMAL_PRIORITY_CLASS))
            else:
                mapping = {"low": 10, "normal": 0, "high": -5}
                p.nice(mapping.get(level, 0))
            return {"ok": True, "message": f"Set PID {pid} priority to {level}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    if cmd == "suspend_process":
        pid = int(params.get("pid", 0))
        try:
            import psutil  # type: ignore
            psutil.Process(pid).suspend()
            return {"ok": True, "message": f"Suspended PID {pid}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    if cmd == "resume_process":
        pid = int(params.get("pid", 0))
        try:
            import psutil  # type: ignore
            psutil.Process(pid).resume()
            return {"ok": True, "message": f"Resumed PID {pid}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    if cmd == "set_process_affinity":
        pid = int(params.get("pid", 0))
        cores = [int(c) for c in (params.get("cores") or []) if int(c) >= 0]
        try:
            import psutil  # type: ignore
            p = psutil.Process(pid)
            if cores and hasattr(p, "cpu_affinity"):
                p.cpu_affinity(cores)
                return {"ok": True, "message": f"Pinned PID {pid} to cores {cores}"}
            return {"ok": False, "error": "No valid cores or affinity unsupported"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    if cmd == "set_cpu_boost_mode":
        mode = str(params.get("mode", "enabled")).lower()
        mode_idx = {"disabled": "0", "enabled": "1", "aggressive": "2", "efficient": "3"}.get(mode)
        if mode_idx is None:
            return {"ok": False, "error": f"Unknown boost mode: {mode}"}
        if os.name == "nt":
            rc1, _o1, e1 = _run_cmd_full(["powercfg", "/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE", mode_idx])
            _run_cmd_full(["powercfg", "/setdcvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PERFBOOSTMODE", mode_idx])
            _run_cmd_full(["powercfg", "/setactive", "SCHEME_CURRENT"])
            if rc1 != 0:
                return {"ok": False, "error": e1 or "Failed to set CPU boost mode"}
            return {"ok": True, "message": f"CPU Boost Mode set to {mode}"}
        return {"ok": False, "error": "CPU Boost Mode control requires Windows powercfg"}

    if cmd == "set_cpu_throttle":
        max_pct = max(10, min(100, int(params.get("max_pct", 100))))
        min_pct = max(5, min(max_pct, int(params.get("min_pct", 5))))
        if os.name == "nt":
            _run_cmd_full(["powercfg", "/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PROCTHROTTLEMIN", str(min_pct)])
            rc, _o, err = _run_cmd_full(["powercfg", "/setacvalueindex", "SCHEME_CURRENT", "SUB_PROCESSOR", "PROCTHROTTLEMAX", str(max_pct)])
            _run_cmd_full(["powercfg", "/setactive", "SCHEME_CURRENT"])
            if rc != 0:
                return {"ok": False, "error": err or "Failed to set CPU throttle limits"}
            return {"ok": True, "message": f"CPU clock state capped to {min_pct}%–{max_pct}%"}
        return {"ok": False, "error": "CPU throttle cap requires Windows powercfg"}

    if cmd == "set_gpu_clocks":
        gpu_idx = int(params.get("gpu_index", 0))
        min_mhz = int(params.get("min_mhz", 300))
        max_mhz = int(params.get("max_mhz", 1500))
        if not shutil.which("nvidia-smi"):
            return {"ok": False, "error": "nvidia-smi not found"}
        rc, out, err = _run_cmd_full(["nvidia-smi", "-i", str(gpu_idx), "-lgc", f"{min_mhz},{max_mhz}"])
        if rc != 0:
            return {"ok": False, "error": err or out or "Requires Administrator privileges to lock GPU clocks"}
        return {"ok": True, "message": f"GPU {gpu_idx} clocks locked to {min_mhz}–{max_mhz} MHz"}

    if cmd == "reset_gpu_clocks":
        gpu_idx = int(params.get("gpu_index", 0))
        if not shutil.which("nvidia-smi"):
            return {"ok": False, "error": "nvidia-smi not found"}
        rc, out, err = _run_cmd_full(["nvidia-smi", "-i", str(gpu_idx), "-rgc"])
        if rc != 0:
            return {"ok": False, "error": err or out or "Requires Administrator privileges"}
        return {"ok": True, "message": f"GPU {gpu_idx} clocks reset to auto boost"}

    if cmd == "trim_memory":
        trimmed = 0
        if os.name == "nt":
            try:
                psapi = ctypes.windll.psapi
                k32 = ctypes.windll.kernel32
                import psutil  # type: ignore
                for p in psutil.process_iter(["pid"]):
                    h = k32.OpenProcess(0x0100 | 0x0400, False, int(p.info["pid"]))
                    if h:
                        if psapi.EmptyWorkingSet(h):
                            trimmed += 1
                        k32.CloseHandle(h)
            except Exception:
                pass
        return {"ok": True, "message": f"Trimmed working sets on {trimmed} process(es)"}

    if cmd == "set_brightness":
        level = max(5, min(100, int(params.get("level", 75))))
        if os.name == "nt":
            rc, _out, err = _run_powershell_full(
                f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{level})"
            )
            if rc != 0:
                return {"ok": False, "error": err or "Monitor does not expose WMI brightness control"}
            return {"ok": True, "message": f"Brightness set to {level}%"}
        if shutil.which("brightnessctl"):
            rc, _out, err = _run_cmd_full(["brightnessctl", "set", f"{level}%"])
            return {"ok": rc == 0, "message": f"Brightness set to {level}%", "error": err}
        return {"ok": False, "error": "Brightness control not supported on this display"}

    if cmd == "set_power_plan":
        plan = str(params.get("plan", "balanced")).lower()
        if os.name == "nt":
            guids = {
                "power_saver": "a1841308-3541-4fab-bc81-f71556f20b4a",
                "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
                "high_performance": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
            }
            guid = guids.get(plan)
            if not guid:
                return {"ok": False, "error": f"Unknown power plan: {plan}"}
            rc, _out, err = _run_cmd_full(["powercfg", "/setactive", guid])
            if rc != 0:
                return {"ok": False, "error": err or "powercfg failed (scheme may be hidden by Modern Standby)"}
            return {"ok": True, "message": f"Power plan switched to {plan}"}
        if shutil.which("cpupower"):
            gov = "performance" if plan == "high_performance" else ("powersave" if plan == "power_saver" else "schedutil")
            rc, _out, err = _run_cmd_full(["cpupower", "frequency-set", "-g", gov])
            return {"ok": rc == 0, "message": f"CPU governor set to {gov}", "error": err}
        return {"ok": False, "error": "Power plan control requires Windows powercfg or Linux cpupower"}

    if cmd == "set_gpu_power_limit":
        gpu_idx = int(params.get("gpu_index", 0))
        watts = int(params.get("watts", 120))
        if not shutil.which("nvidia-smi"):
            return {"ok": False, "error": "nvidia-smi not found"}
        rc, out, err = _run_cmd_full(["nvidia-smi", "-i", str(gpu_idx), "-pl", str(watts)])
        if rc != 0:
            return {"ok": False, "error": err or out or "Requires Administrator privileges to change GPU TDP"}
        return {"ok": True, "message": out or f"GPU {gpu_idx} power limit set to {watts}W"}

    if cmd == "flush_dns":
        if os.name == "nt":
            rc, out, err = _run_cmd_full(["ipconfig", "/flushdns"])
            return {"ok": rc == 0, "message": out or "DNS cache flushed", "error": err}
        if shutil.which("resolvectl"):
            rc, _out, err = _run_cmd_full(["resolvectl", "flush-caches"])
            return {"ok": rc == 0, "message": "DNS cache flushed", "error": err}
        return {"ok": False, "error": "No DNS flush utility found"}

    if cmd == "purge_workspaces":
        target_ws = workspace_root or os.path.join(os.getcwd(), ".shac_workspaces")
        removed = 0
        if os.path.isdir(target_ws):
            for name in os.listdir(target_ws):
                p = os.path.join(target_ws, name)
                try:
                    if os.path.isdir(p):
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        os.remove(p)
                    removed += 1
                except Exception:
                    pass
        return {"ok": True, "message": f"Purged {removed} workspace item(s)"}

    if cmd == "lock_screen":
        if os.name == "nt":
            ctypes.windll.user32.LockWorkStation()
            return {"ok": True, "message": "Workstation locked"}
        if shutil.which("loginctl"):
            _run_cmd(["loginctl", "lock-session"])
            return {"ok": True, "message": "Session locked"}
        return {"ok": False, "error": "Lock screen not supported on this OS"}

    if cmd == "power_action":
        act = str(params.get("action", "")).lower()
        if os.name == "nt":
            if act == "sleep":
                subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
                return {"ok": True, "message": "Entering sleep mode"}
            if act == "restart":
                subprocess.Popen(["shutdown", "/r", "/t", "3"])
                return {"ok": True, "message": "Restarting in 3s"}
            if act == "shutdown":
                subprocess.Popen(["shutdown", "/s", "/t", "3"])
                return {"ok": True, "message": "Shutting down in 3s"}
        else:
            if act == "sleep":
                subprocess.Popen(["systemctl", "suspend"])
                return {"ok": True, "message": "Suspending"}
            if act == "restart":
                subprocess.Popen(["systemctl", "reboot"])
                return {"ok": True, "message": "Rebooting"}
            if act == "shutdown":
                subprocess.Popen(["systemctl", "poweroff"])
                return {"ok": True, "message": "Shutting down"}
        return {"ok": False, "error": f"Unknown power action: {act}"}

    if cmd == "set_compute_policy":
        try:
            try:
                from compute_guard import set_compute_policy  # type: ignore
            except Exception:
                from worker.compute_guard import set_compute_policy
            apps_root = os.path.join(os.path.dirname(workspace_root), ".shac_apps") if workspace_root else ""
            updated = set_compute_policy(params, apps_root)
            if "performance_mode" in params and params.get("sync_power_plan", True):
                pm_map = {"eco": "power_saver", "balanced": "balanced", "performance": "high_performance"}
                target_plan = pm_map.get(str(updated.get("performance_mode")), "balanced")
                execute_hardware_control("set_power_plan", {"plan": target_plan}, workspace_root)
            return {"ok": True, "message": f"Compute policy updated ({updated.get('execution_state')}, {updated.get('performance_mode')}, {updated.get('max_cpu_percent')}% CPU)", "policy": updated}
        except Exception as exc:
            return {"ok": False, "error": f"Failed to update compute policy: {exc}"}

    return {"ok": False, "error": f"Unsupported hardware command: {cmd}"}
