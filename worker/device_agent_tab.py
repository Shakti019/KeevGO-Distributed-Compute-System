"""KeevGO Device Agent Floating Tab — White Glassmorphism HUD.

Thread-safe pywebview Edge WebView2 HUD (no cross-thread WinForms calls)
featuring White Theme Glassmorphism, live CPU/RAM/GPU/Disk telemetry,
smooth dual-line SVG sparkline, control icons, and Close (×) button.
"""

from __future__ import annotations

from collections import deque
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from typing import Deque, Dict, Optional

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.abspath(os.path.join(_THIS_DIR, ".."))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

try:
    from worker.os_controller import OSController
except Exception:
    OSController = None  # type: ignore


def read_control_state(state_file: str) -> dict:
    if os.path.isfile(state_file):
        try:
            with open(state_file, "r", encoding="utf-8") as handle:
                data = json.load(handle)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {"full_control": False, "updated_at": 0.0}


def write_control_state(
    state_file: str,
    full_control: bool,
    node_name: str = "",
    disconnect: bool = False,
) -> dict:
    os.makedirs(os.path.dirname(os.path.abspath(state_file)), exist_ok=True)
    payload = {
        "full_control": bool(full_control),
        "node_name": node_name or platform.node(),
        "disconnect": bool(disconnect),
        "updated_at": time.time(),
    }
    with open(state_file, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
    return payload


_FLOATING_TAB_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>KeevGO Node HUD</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; }
  html, body {
    width: 100%; height: 100%;
    background: #eef4fb;
    color: #0f172a;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    overflow: hidden;
  }
  .shell {
    width: 100%; height: 100%;
    padding: 13px 14px;
    background:
      radial-gradient(circle at 12% 8%, rgba(56, 189, 248, 0.20), transparent 48%),
      radial-gradient(circle at 88% 92%, rgba(16, 185, 129, 0.18), transparent 48%),
      linear-gradient(145deg, rgba(255, 255, 255, 0.94), rgba(241, 246, 253, 0.90));
    border: 1px solid rgba(15, 23, 42, 0.10);
    border-radius: 14px;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.9);
    display: flex; flex-direction: column; justify-content: space-between; gap: 8px;
  }
  .topbar {
    display: flex; align-items: center; justify-content: space-between;
    -webkit-app-region: drag; cursor: move;
  }
  .brand { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .logo-badge {
    width: 26px; height: 26px; border-radius: 8px;
    background: linear-gradient(135deg, #0284c7, #10b981);
    color: #ffffff; font-size: 12px; font-weight: 800;
    display: flex; align-items: center; justify-content: center; flex-shrink: 0;
    box-shadow: 0 3px 10px rgba(2, 132, 199, 0.25);
  }
  .title-wrap { min-width: 0; }
  .title { font-size: 12.5px; font-weight: 700; color: #0f172a; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .sub { font-size: 10px; color: #64748b; display: flex; align-items: center; gap: 5px; }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: #10b981; box-shadow: 0 0 6px rgba(16,185,129,0.7); display: inline-block; }
  .dot.paused { background: #f59e0b; box-shadow: 0 0 6px rgba(245,158,11,0.7); }
  .win-ctrls { display: flex; align-items: center; gap: 5px; -webkit-app-region: no-drag; }
  .pill {
    font-size: 9.5px; font-weight: 700; padding: 3px 8px; border-radius: 999px;
    background: rgba(16,185,129,0.14); color: #047857; border: 1px solid rgba(16,185,129,0.32);
  }
  .pill.paused { background: rgba(245,158,11,0.15); color: #b45309; border-color: rgba(245,158,11,0.35); }
  .icon-btn {
    width: 24px; height: 24px; border-radius: 7px;
    border: 1px solid rgba(15,23,42,0.10);
    background: rgba(255,255,255,0.75);
    color: #475569; font-size: 12px; line-height: 1;
    cursor: pointer; display: flex; align-items: center; justify-content: center;
    transition: all 0.15s;
  }
  .icon-btn:hover { background: #ffffff; color: #0f172a; border-color: rgba(15,23,42,0.22); }
  .icon-btn.close:hover { background: #fee2e2; border-color: #fca5a5; color: #dc2626; }
  .stats-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }
  .stat-card {
    background: rgba(255, 255, 255, 0.72);
    backdrop-filter: blur(10px);
    border: 1px solid rgba(15, 23, 42, 0.08);
    border-radius: 9px; padding: 6px 8px;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
  }
  .s-lbl { font-size: 9.5px; color: #64748b; display: flex; align-items: center; justify-content: space-between; font-weight: 600; }
  .s-val { font-size: 13.5px; font-weight: 800; color: #0f172a; margin-top: 2px; }
  .s-sub { font-size: 9px; color: #64748b; margin-top: 1px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .s-val.cpu { color: #0284c7; }
  .s-val.ram { color: #059669; }
  .s-val.gpu { color: #7c3aed; }
  .s-val.disk { color: #d97706; }
  .chart-card {
    background: rgba(255, 255, 255, 0.75);
    border: 1px solid rgba(15, 23, 42, 0.08);
    border-radius: 9px; padding: 5px 8px; height: 50px;
    position: relative;
  }
  .legend {
    position: absolute; top: 4px; right: 8px;
    font-size: 9px; color: #64748b; display: flex; gap: 8px;
  }
  .legend span { display: flex; align-items: center; gap: 3px; }
  .legend i { width: 7px; height: 2px; display: inline-block; border-radius: 2px; }
  svg { width: 100%; height: 100%; display: block; }
  .actions { display: flex; gap: 6px; -webkit-app-region: no-drag; }
  .btn {
    flex: 1; height: 30px;
    border: 1px solid rgba(15, 23, 42, 0.10);
    background: rgba(255, 255, 255, 0.85); color: #1e293b;
    border-radius: 8px; font-size: 11px; font-weight: 600;
    cursor: pointer; transition: all 0.15s;
    display: flex; align-items: center; justify-content: center; gap: 5px;
  }
  .btn:hover { background: #ffffff; border-color: rgba(15, 23, 42, 0.22); transform: translateY(-0.5px); }
  .btn.browser { background: rgba(14, 165, 233, 0.12); border-color: rgba(2, 132, 199, 0.30); color: #0369a1; }
  .btn.browser:hover { background: rgba(14, 165, 233, 0.20); }
  .btn.danger { color: #dc2626; background: rgba(254, 226, 226, 0.55); border-color: rgba(239, 68, 68, 0.25); }
  .btn.danger:hover { background: rgba(254, 202, 202, 0.85); }
</style>
</head>
<body>
<div class="shell">
  <div class="topbar">
    <div class="brand">
      <div class="logo-badge">K</div>
      <div class="title-wrap">
        <div class="title" id="nodeName">KeevGO Node</div>
        <div class="sub"><span id="dot" class="dot"></span><span id="endpointText">Global Relay</span></div>
      </div>
    </div>
    <div class="win-ctrls">
      <div id="statusPill" class="pill">ACTIVE</div>
      <button class="icon-btn" title="Minimize" onclick="minimizeTab()">&#8211;</button>
      <button class="icon-btn close" title="Close HUD" onclick="closeTab()">&#10005;</button>
    </div>
  </div>

  <div class="stats-grid">
    <div class="stat-card">
      <div class="s-lbl"><span>&#9889; CPU</span><span id="coresTxt">--</span></div>
      <div class="s-val cpu" id="cpuVal">0.0%</div>
      <div class="s-sub" id="freqTxt">-- MHz</div>
    </div>
    <div class="stat-card">
      <div class="s-lbl"><span>&#128190; RAM</span></div>
      <div class="s-val ram" id="ramVal">0.0%</div>
      <div class="s-sub" id="memInfo">-- / -- GB</div>
    </div>
    <div class="stat-card">
      <div class="s-lbl"><span>&#127918; GPU</span></div>
      <div class="s-val gpu" id="gpuVal">--</div>
      <div class="s-sub" id="gpuTemp">--</div>
    </div>
    <div class="stat-card">
      <div class="s-lbl"><span>&#128436; DISK</span></div>
      <div class="s-val disk" id="diskVal">0%</div>
      <div class="s-sub" id="diskInfo">-- free</div>
    </div>
  </div>

  <div class="chart-card">
    <div class="legend">
      <span><i style="background:#0284c7;"></i>CPU</span>
      <span><i style="background:#059669;"></i>RAM</span>
    </div>
    <svg viewBox="0 0 360 38" preserveAspectRatio="none">
      <polyline id="cpuLine" fill="none" stroke="#0284c7" stroke-width="2.1" stroke-linecap="round" points="0,35 360,35" />
      <polyline id="ramLine" fill="none" stroke="#059669" stroke-width="1.6" points="0,35 360,35" />
    </svg>
  </div>

  <div class="actions">
    <button class="btn" id="btnToggle" onclick="toggleControl()">&#9208; Pause</button>
    <button class="btn browser" onclick="openBrowser()">&#127760; AI Browser</button>
    <button class="btn danger" onclick="disconnectNode()">&#9211; Disconnect</button>
  </div>
</div>

<script>
  function toPoints(arr) {
    if (!arr || arr.length < 2) return "0,35 360,35";
    const step = 360 / (arr.length - 1);
    return arr.map((v, i) => `${(i * step).toFixed(1)},${(35 - (Math.min(100, Math.max(0, v)) * 0.30)).toFixed(1)}`).join(" ");
  }

  async function refresh() {
    try {
      if (!window.pywebview?.api) return;
      const s = await window.pywebview.api.get_telemetry();
      if (s.disconnect) {
        await window.pywebview.api.close_window();
        return;
      }
      document.getElementById("nodeName").textContent = s.node_name || "KeevGO Node";
      document.getElementById("endpointText").textContent = s.endpoint || "Global Relay";
      document.getElementById("cpuVal").textContent = s.cpu.toFixed(1) + "%";
      document.getElementById("coresTxt").textContent = s.cores + "C";
      document.getElementById("freqTxt").textContent = s.cpu_mhz ? (s.cpu_mhz + " MHz") : "Live";
      document.getElementById("ramVal").textContent = s.ram.toFixed(1) + "%";
      document.getElementById("memInfo").textContent = s.ram_used + "/" + s.ram_total + " GB";
      document.getElementById("gpuVal").textContent = s.gpu_pct !== null ? (s.gpu_pct + "%") : "N/A";
      document.getElementById("gpuTemp").textContent = s.gpu_temp !== null ? (s.gpu_temp + "°C") : (s.gpu_name || "Integrated");
      document.getElementById("diskVal").textContent = Math.round(s.disk_pct || 0) + "%";
      document.getElementById("diskInfo").textContent = s.disk_free + " GB free";
      document.getElementById("cpuLine").setAttribute("points", toPoints(s.cpu_hist));
      document.getElementById("ramLine").setAttribute("points", toPoints(s.ram_hist));

      const pill = document.getElementById("statusPill");
      const dot = document.getElementById("dot");
      const btn = document.getElementById("btnToggle");
      if (s.full_control) {
        pill.textContent = "ACTIVE"; pill.classList.remove("paused"); dot.classList.remove("paused"); btn.innerHTML = "&#9208; Pause";
      } else {
        pill.textContent = "PAUSED"; pill.classList.add("paused"); dot.classList.add("paused"); btn.innerHTML = "&#9654; Resume";
      }
    } catch (e) {}
  }

  async function toggleControl() { if (window.pywebview?.api) { await window.pywebview.api.toggle_control(); refresh(); } }
  async function openBrowser() { if (window.pywebview?.api) await window.pywebview.api.launch_browser(); }
  async function minimizeTab() { if (window.pywebview?.api) await window.pywebview.api.minimize(); }
  async function closeTab() { if (window.pywebview?.api) await window.pywebview.api.close_window(); }
  async function disconnectNode() { if (window.pywebview?.api) await window.pywebview.api.disconnect(); }

  window.addEventListener("pywebviewready", () => {
    refresh();
    setInterval(refresh, 1000);
  });
</script>
</body>
</html>
"""


class _FloatingTabAPI:
    def __init__(self, endpoint: str, state_file: str):
        self.endpoint = endpoint
        self.state_file = state_file
        self._window = None
        self._cpu_hist: Deque[float] = deque([0.0] * 24, maxlen=24)
        self._ram_hist: Deque[float] = deque([0.0] * 24, maxlen=24)
        self._psutil = None
        self._cpu_primed = False
        self._gpu_cache: tuple[float, Optional[int], Optional[int], str] = (0.0, None, None, "")
        try:
            import psutil  # type: ignore
            self._psutil = psutil
            psutil.cpu_percent(interval=None)
        except Exception:
            pass

    def _read_gpu_cached(self) -> tuple[Optional[int], Optional[int], str]:
        now = time.monotonic()
        if (now - self._gpu_cache[0]) < 4.0:
            return self._gpu_cache[1], self._gpu_cache[2], self._gpu_cache[3]
        pct, temp, name = None, None, ""
        if shutil.which("nvidia-smi"):
            try:
                res = subprocess.run(
                    ["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu,name", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=2,
                    creationflags=0x08000000 if os.name == "nt" else 0,
                )
                if res.returncode == 0 and res.stdout.strip():
                    parts = [p.strip() for p in res.stdout.strip().splitlines()[0].split(",")]
                    if len(parts) >= 3:
                        pct = int(float(parts[0]))
                        temp = int(float(parts[1]))
                        name = parts[2][:16]
            except Exception:
                pass
        self._gpu_cache = (now, pct, temp, name)
        return pct, temp, name

    def get_telemetry(self) -> Dict[str, object]:
        cpu = 0.0
        ram = 0.0
        ram_used = 0.0
        ram_total = 0.0
        disk_pct = 0.0
        disk_free = 0.0
        cpu_mhz = 0
        cores = os.cpu_count() or 2
        if self._psutil is not None:
            try:
                if not self._cpu_primed:
                    time.sleep(0.15)
                    self._cpu_primed = True
                cpu = float(self._psutil.cpu_percent(interval=None))
                freq = self._psutil.cpu_freq()
                cpu_mhz = int(freq.current) if freq else 0
                vm = self._psutil.virtual_memory()
                ram = float(vm.percent)
                ram_used = round(vm.used / (1024 ** 3), 1)
                ram_total = round(vm.total / (1024 ** 3), 1)
                du = self._psutil.disk_usage(os.path.splitdrive(os.getcwd())[0] + "\\" if os.name == "nt" else "/")
                disk_pct = float(du.percent)
                disk_free = round(du.free / (1024 ** 3), 0)
            except Exception:
                pass
        gpu_pct, gpu_temp, gpu_name = self._read_gpu_cached()
        self._cpu_hist.append(cpu)
        self._ram_hist.append(ram)
        st = read_control_state(self.state_file)
        return {
            "node_name": platform.node(),
            "endpoint": self.endpoint,
            "cpu": cpu,
            "cpu_mhz": cpu_mhz,
            "ram": ram,
            "ram_used": ram_used,
            "ram_total": ram_total,
            "gpu_pct": gpu_pct,
            "gpu_temp": gpu_temp,
            "gpu_name": gpu_name,
            "disk_pct": disk_pct,
            "disk_free": int(disk_free),
            "cores": cores,
            "full_control": bool(st.get("full_control", True)),
            "disconnect": bool(st.get("disconnect", False)),
            "cpu_hist": list(self._cpu_hist),
            "ram_hist": list(self._ram_hist),
        }

    def toggle_control(self) -> bool:
        st = read_control_state(self.state_file)
        new_val = not bool(st.get("full_control", True))
        write_control_state(self.state_file, new_val, node_name=platform.node(), disconnect=False)
        return new_val

    def launch_browser(self) -> None:
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "run-app", "ai_browser", self.endpoint, self.state_file]
        else:
            cmd = [sys.executable, os.path.join(_THIS_DIR, "ai_browser.py"), self.endpoint, self.state_file]
        env = dict(os.environ)
        env.pop("_MEIPASS2", None)
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        kwargs: Dict[str, object] = {"env": env}
        if os.name == "nt":
            kwargs["creationflags"] = 0x00000200 | 0x00000008
        subprocess.Popen(cmd, **kwargs)  # type: ignore[arg-type]

    def minimize(self) -> None:
        if self._window is not None:
            try:
                self._window.minimize()
            except Exception:
                pass

    def close_window(self) -> None:
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass

    def disconnect(self) -> None:
        write_control_state(self.state_file, False, node_name=platform.node(), disconnect=True)
        self.close_window()


def run_device_tab(endpoint: str = "Global Relay", state_file: Optional[str] = None) -> int:
    resolved_state = state_file or os.path.join(os.path.expanduser("~"), ".keevgo", "control_state.json")
    if not os.path.isfile(resolved_state):
        write_control_state(resolved_state, True, node_name=platform.node(), disconnect=False)

    try:
        import webview  # type: ignore
    except Exception:
        print(f"[KeevGO Tab] pywebview unavailable; monitoring {resolved_state}", flush=True)
        while True:
            if read_control_state(resolved_state).get("disconnect"):
                return 0
            time.sleep(1.5)

    api = _FloatingTabAPI(endpoint=endpoint, state_file=resolved_state)
    win = webview.create_window(
        "KeevGO Node HUD",
        html=_FLOATING_TAB_HTML,
        js_api=api,
        width=428,
        height=260,
        frameless=True,
        on_top=True,
        easy_drag=True,
        resizable=False,
        background_color="#eef4fb",
    )
    api._window = win
    webview.start()
    return 0


def main() -> int:
    endpoint = sys.argv[1] if len(sys.argv) > 1 else "Global Relay"
    state_file = sys.argv[2] if len(sys.argv) > 2 else None
    return run_device_tab(endpoint=endpoint, state_file=state_file)


if __name__ == "__main__":
    sys.exit(main())
