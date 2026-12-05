"""Per-Device Compute Grid Execution Policy & OS Resource Slicer (Windows Job Objects / Linux Affinity)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_COMPUTE_POLICY: Dict[str, Any] = {
    "execution_state": "accepting",  # accepting | paused | draining
    "performance_mode": "balanced",  # eco | balanced | performance
    "max_cpu_percent": 100,
    "max_ram_mb": 0,
    "max_concurrent_tasks": 4,
    "thermal_ceiling_c": 95,
    "cpu_affinity_cores": [],
    "gpu_device_ids": [],  # [] = all GPUs, [-1] = CPU only, [0, ...] = specific GPU indices
}


def _policy_file(apps_root: str = "") -> Path:
    base = Path(apps_root) if apps_root else (Path.cwd() / ".shac_apps")
    if base.name == "device_agent":
        base = base.parent
    base.mkdir(parents=True, exist_ok=True)
    return base / "compute_policy.json"


def get_compute_policy(apps_root: str = "") -> Dict[str, Any]:
    path = _policy_file(apps_root)
    policy = dict(DEFAULT_COMPUTE_POLICY)
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                policy.update(raw)
        except Exception:
            pass
    return policy


def set_compute_policy(updates: Dict[str, Any], apps_root: str = "") -> Dict[str, Any]:
    policy = get_compute_policy(apps_root)
    if "execution_state" in updates:
        st = str(updates["execution_state"]).lower()
        if st in ("accepting", "paused", "draining"):
            policy["execution_state"] = st
    if "performance_mode" in updates:
        pm = str(updates["performance_mode"]).lower()
        if pm in ("eco", "balanced", "performance"):
            policy["performance_mode"] = pm
    if "max_cpu_percent" in updates:
        policy["max_cpu_percent"] = max(10, min(100, int(updates["max_cpu_percent"])))
    if "max_ram_mb" in updates:
        policy["max_ram_mb"] = max(0, int(updates["max_ram_mb"]))
    if "max_concurrent_tasks" in updates:
        policy["max_concurrent_tasks"] = max(1, min(32, int(updates["max_concurrent_tasks"])))
    if "thermal_ceiling_c" in updates:
        val = int(updates["thermal_ceiling_c"])
        policy["thermal_ceiling_c"] = 0 if val <= 0 else max(60, min(105, val))
    if "cpu_affinity_cores" in updates and isinstance(updates["cpu_affinity_cores"], list):
        policy["cpu_affinity_cores"] = [int(c) for c in updates["cpu_affinity_cores"] if int(c) >= 0]
    if "gpu_device_ids" in updates and isinstance(updates["gpu_device_ids"], list):
        policy["gpu_device_ids"] = [int(g) for g in updates["gpu_device_ids"]]

    path = _policy_file(apps_root)
    path.write_text(json.dumps(policy, indent=2), encoding="utf-8")
    return policy


def check_execution_allowed(
    apps_root: str = "",
    current_temp_c: Optional[float] = None,
) -> Tuple[bool, str]:
    policy = get_compute_policy(apps_root)
    state = str(policy.get("execution_state", "accepting"))
    if state == "paused":
        return False, "Node compute execution is paused by grid operator."
    if state == "draining":
        return False, "Node is draining existing tasks and not accepting new jobs."
    ceiling = int(policy.get("thermal_ceiling_c") or 0)
    if ceiling > 0 and current_temp_c is not None and current_temp_c >= ceiling:
        return False, f"Thermal safety ceiling reached ({current_temp_c:.1f}C >= {ceiling}C)."
    return True, ""


def apply_gpu_env(env: Dict[str, str], policy: Dict[str, Any]) -> Dict[str, str]:
    """Pin CUDA/HIP/Vulkan visibility according to node compute policy."""
    gpu_ids = policy.get("gpu_device_ids")
    if isinstance(gpu_ids, list) and len(gpu_ids) > 0:
        if len(gpu_ids) == 1 and int(gpu_ids[0]) < 0:
            env["CUDA_VISIBLE_DEVICES"] = ""
            env["HIP_VISIBLE_DEVICES"] = ""
            env["KEEVGO_GPU_MODE"] = "cpu_only"
        else:
            joined = ",".join(str(int(g)) for g in gpu_ids if int(g) >= 0)
            env["CUDA_VISIBLE_DEVICES"] = joined
            env["HIP_VISIBLE_DEVICES"] = joined
            env["KEEVGO_GPU_MODE"] = f"pinned:{joined}"
    return env


def apply_os_limits_to_pid(pid: int, policy: Dict[str, Any]) -> Dict[str, Any]:
    """Apply priority, CPU core affinity, and Windows Job Object CPU/RAM caps to a worker PID."""
    applied: List[str] = []
    try:
        import psutil  # type: ignore

        proc = psutil.Process(pid)
        mode = str(policy.get("performance_mode", "balanced"))
        if os.name == "nt":
            prio_map = {
                "eco": psutil.BELOW_NORMAL_PRIORITY_CLASS,
                "balanced": psutil.NORMAL_PRIORITY_CLASS,
                "performance": psutil.ABOVE_NORMAL_PRIORITY_CLASS,
            }
            proc.nice(prio_map.get(mode, psutil.NORMAL_PRIORITY_CLASS))
        else:
            nice_map = {"eco": 10, "balanced": 0, "performance": -5}
            try:
                proc.nice(nice_map.get(mode, 0))
            except Exception:
                pass
        applied.append(f"mode={mode}")

        cores = policy.get("cpu_affinity_cores") or []
        if cores and hasattr(proc, "cpu_affinity"):
            valid = [c for c in cores if 0 <= int(c) < (os.cpu_count() or 1)]
            if valid:
                proc.cpu_affinity(valid)
                applied.append(f"affinity={valid}")
    except Exception:
        pass

    if os.name == "nt":
        max_cpu = int(policy.get("max_cpu_percent") or 100)
        if max_cpu < 100:
            try:
                if _apply_win32_cpu_cap(pid, max_cpu):
                    applied.append(f"cpu_cap={max_cpu}%")
            except Exception:
                pass

    return {"ok": True, "applied": applied}


def _apply_win32_cpu_cap(pid: int, max_cpu_percent: int) -> bool:
    """Use Win32 Job Object CPU_RATE_CONTROL_HARD_CAP on Windows."""
    if os.name != "nt":
        return False

    class _JOBOBJECT_CPU_RATE_CONTROL_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("ControlFlags", wintypes.DWORD),
            ("CpuRate", wintypes.DWORD),
        ]

    kernel32 = ctypes.windll.kernel32
    PROCESS_SET_QUOTA = 0x0100
    PROCESS_TERMINATE = 0x0001
    JobObjectCpuRateControlInformation = 15
    JOB_OBJECT_CPU_RATE_CONTROL_ENABLE = 0x1
    JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP = 0x4

    h_proc = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, int(pid))
    if not h_proc:
        return False
    h_job = kernel32.CreateJobObjectW(None, None)
    if not h_job:
        kernel32.CloseHandle(h_proc)
        return False
    try:
        info = _JOBOBJECT_CPU_RATE_CONTROL_INFORMATION()
        info.ControlFlags = JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP
        info.CpuRate = max(100, min(10000, int(max_cpu_percent) * 100))
        ok1 = kernel32.SetInformationJobObject(
            h_job,
            JobObjectCpuRateControlInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        ok2 = kernel32.AssignProcessToJobObject(h_job, h_proc)
        return bool(ok1 and ok2)
    finally:
        kernel32.CloseHandle(h_proc)
