"""KeevGO Device Agent Floating Tab — Exact KeevGO White Glassmorphism HUD.

Single-instance, zero-console detached WebView2 HUD (520x356) matching
KeevGO's `.keevgo-ambient-light` design system with real CPU/RAM/GPU/Disk
telemetry, smooth SVG area+line graph, crisp SVG icons, and Close (×) button.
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
    background-color: #fafafa;
    color: #18181b;
    font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    overflow: hidden;
    -webkit-font-smoothing: antialiased;
  }
  .shell {
    width: 100%; height: 100%;
    padding: 16px 18px;
    background-color: #fafafa;
    background-image:
      radial-gradient(circle at 0% 20%, rgba(167, 243, 208, 0.28) 0%, transparent 42%),
      radial-gradient(circle at 100% 15%, rgba(191, 219, 254, 0.30) 0%, transparent 42%);
    border: 1px solid rgba(24, 24, 27, 0.10);
    border-radius: 16px;
    display: flex; flex-direction: column; justify-content: space-between; gap: 12px;
  }
  .topbar {
    display: flex; align-items: center; justify-content: space-between;
    -webkit-app-region: drag; cursor: move;
  }
  .brand { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .logo-badge {
    width: 32px; height: 32px; border-radius: 10px;
    background: rgba(255, 255, 255, 0.85);
    border: 1px solid rgba(24, 24, 27, 0.09);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.05);
    display: flex; align-items: center; justify-content: center; flex-shrink: 0;
  }
  .title-wrap { min-width: 0; }
  .title { font-size: 14px; font-weight: 700; color: #09090b; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; letter-spacing: -0.2px; }
  .sub { font-size: 11px; color: #71717a; display: flex; align-items: center; gap: 6px; margin-top: 1px; }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: #10b981; box-shadow: 0 0 8px rgba(16,185,129,0.65); display: inline-block; }
  .dot.paused { background: #f59e0b; box-shadow: 0 0 8px rgba(245,158,11,0.65); }
  .win-ctrls { display: flex; align-items: center; gap: 6px; -webkit-app-region: no-drag; }
  .pill {
    font-size: 10px; font-weight: 700; padding: 4px 10px; border-radius: 999px;
    background: rgba(16,185,129,0.12); color: #059669; border: 1px solid rgba(16,185,129,0.28);
    letter-spacing: 0.3px;
  }
  .pill.paused { background: rgba(245,158,11,0.12); color: #d97706; border-color: rgba(245,158,11,0.3); }
  .icon-btn {
    width: 28px; height: 28px; border-radius: 8px;
    border: 1px solid rgba(24,24,27,0.08);
    background: rgba(255,255,255,0.75);
    color: #52525b; cursor: pointer;
    display: flex; align-items: center; justify-content: center;
    transition: all 0.15s;
  }
  .icon-btn:hover { background: #ffffff; color: #09090b; border-color: rgba(24,24,27,0.2); }
  .icon-btn.close:hover { background: #fee2e2; border-color: #fca5a5; color: #dc2626; }

  .stats-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 9px; }
  .stat-card {
    background: rgba(255, 255, 255, 0.72);
    backdrop-filter: blur(14px);
    border: 1px solid rgba(24, 24, 27, 0.08);
    border-radius: 12px; padding: 10px 11px;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.03);
  }
  .s-hdr { display: flex; align-items: center; justify-content: space-between; margin-bottom: 5px; }
  .s-lbl { font-size: 10.5px; color: #71717a; font-weight: 600; display: flex; align-items: center; gap: 5px; }
  .s-meta { font-size: 9.5px; color: #a1a1aa; font-weight: 600; }
  .s-val { font-size: 18px; font-weight: 800; color: #09090b; letter-spacing: -0.4px; }
  .s-sub { font-size: 10px; color: #71717a; margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .cpu-c { color: #0284c7; }
  .ram-c { color: #059669; }
  .gpu-c { color: #7c3aed; }
  .disk-c { color: #d97706; }

  .chart-card {
    background: rgba(255, 255, 255, 0.75);
    backdrop-filter: blur(14px);
    border: 1px solid rgba(24, 24, 27, 0.08);
    border-radius: 12px; padding: 10px 12px; height: 104px;
    display: flex; flex-direction: column; justify-content: space-between;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.03);
  }
  .chart-hdr { display: flex; align-items: center; justify-content: space-between; font-size: 10.5px; font-weight: 600; color: #52525b; }
  .legend { display: flex; gap: 12px; font-size: 10px; color: #71717a; }
  .legend span { display: flex; align-items: center; gap: 5px; }
  .legend i { width: 8px; height: 3px; border-radius: 2px; display: inline-block; }
  .svg-wrap { flex: 1; margin-top: 6px; }
  svg.chart { width: 100%; height: 100%; display: block; }

  .actions { display: flex; gap: 8px; -webkit-app-region: no-drag; }
  .btn {
    flex: 1; height: 36px;
    border: 1px solid rgba(24, 24, 27, 0.09);
    background: rgba(255, 255, 255, 0.84); color: #18181b;
    border-radius: 10px; font-size: 12px; font-weight: 600;
    cursor: pointer; transition: all 0.15s;
    display: flex; align-items: center; justify-content: center; gap: 7px;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
  }
  .btn:hover { background: #ffffff; border-color: rgba(24, 24, 27, 0.22); transform: translateY(-0.5px); }
  .btn.browser { background: rgba(14, 165, 233, 0.10); border-color: rgba(2, 132, 199, 0.26); color: #0369a1; }
  .btn.browser:hover { background: rgba(14, 165, 233, 0.18); }
  .btn.danger { color: #dc2626; background: rgba(254, 226, 226, 0.55); border-color: rgba(239, 68, 68, 0.24); }
  .btn.danger:hover { background: rgba(254, 202, 202, 0.85); }
</style>
</head>
<body>
<div class="shell">
  <div class="topbar">
    <div class="brand">
      <div class="logo-badge">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#0284c7" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 22 8.5 22 15.5 12 22 2 15.5 2 8.5 12 2"/><line x1="12" y1="22" x2="12" y2="15.5"/><polyline points="22 8.5 12 15.5 2 8.5"/></svg>
      </div>
      <div class="title-wrap">
        <div class="title" id="nodeName">KeevGO Node</div>
        <div class="sub"><span id="dot" class="dot"></span><span id="endpointText">Global Relay</span></div>
      </div>
    </div>
    <div class="win-ctrls">
      <div id="statusPill" class="pill">ACTIVE</div>
      <button class="icon-btn" title="Minimize" onclick="minimizeTab()">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="5" y1="12" x2="19" y2="12"/></svg>
      </button>
      <button class="icon-btn close" title="Close HUD" onclick="closeTab()">
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
      </button>
    </div>
  </div>

  <div class="stats-grid">
    <div class="stat-card">
      <div class="s-hdr">
        <span class="s-lbl"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#0284c7" stroke-width="2.2"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/></svg>CPU</span>
        <span class="s-meta" id="coresTxt">--</span>
      </div>
      <div class="s-val cpu-c" id="cpuVal">0.0%</div>
      <div class="s-sub" id="freqTxt">-- MHz</div>
    </div>
    <div class="stat-card">
      <div class="s-hdr">
        <span class="s-lbl"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#059669" stroke-width="2.2"><path d="M6 19v-3M10 19v-3M14 19v-3M18 19v-3M4 8h16v8H4z"/></svg>RAM</span>
      </div>
      <div class="s-val ram-c" id="ramVal">0.0%</div>
      <div class="s-sub" id="memInfo">-- / -- GB</div>
    </div>
    <div class="stat-card">
      <div class="s-hdr">
        <span class="s-lbl"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#7c3aed" stroke-width="2.2"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>GPU</span>
      </div>
      <div class="s-val gpu-c" id="gpuVal">--</div>
      <div class="s-sub" id="gpuTemp">--</div>
    </div>
    <div class="stat-card">
      <div class="s-hdr">
        <span class="s-lbl"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="#d97706" stroke-width="2.2"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>DISK</span>
      </div>
      <div class="s-val disk-c" id="diskVal">0%</div>
      <div class="s-sub" id="diskInfo">-- free</div>
    </div>
  </div>

  <div class="chart-card">
    <div class="chart-hdr">
      <span>Live Telemetry Stream (1s)</span>
      <div class="legend">
        <span><i style="background:#0284c7;"></i>CPU %</span>
        <span><i style="background:#059669;"></i>RAM %</span>
      </div>
    </div>
    <div class="svg-wrap">
      <svg class="chart" viewBox="0 0 460 64" preserveAspectRatio="none">
        <line x1="0" y1="16" x2="460" y2="16" stroke="rgba(24,24,27,0.06)" stroke-dasharray="3 3" />
        <line x1="0" y1="32" x2="460" y2="32" stroke="rgba(24,24,27,0.06)" stroke-dasharray="3 3" />
        <line x1="0" y1="48" x2="460" y2="48" stroke="rgba(24,24,27,0.06)" stroke-dasharray="3 3" />
        <polygon id="cpuArea" fill="rgba(2,132,199,0.10)" points="0,60 460,60" />
        <polyline id="cpuLine" fill="none" stroke="#0284c7" stroke-width="2.2" stroke-linecap="round" points="0,60 460,60" />
        <polyline id="ramLine" fill="none" stroke="#059669" stroke-width="1.8" stroke-linecap="round" points="0,60 460,60" />
      </svg>
    </div>
  </div>

  <div class="actions">
    <button class="btn" id="btnToggle" onclick="toggleControl()">
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>
      <span>Pause Control</span>
    </button>
    <button class="btn browser" onclick="openBrowser()">
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>
      <span>AI Browser</span>
    </button>
    <button class="btn danger" onclick="disconnectNode()">
      <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><line x1="12" y1="2" x2="12" y2="12"/></svg>
      <span>Disconnect</span>
    </button>
  </div>
</div>

<script>
  function toPoints(arr) {
    if (!arr || arr.length < 2) return "0,60 460,60";
    const step = 460 / (arr.length - 1);
    return arr.map((v, i) => `${(i * step).toFixed(1)},${(60 - (Math.min(100, Math.max(0, v)) * 0.54)).toFixed(1)}`).join(" ");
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
      document.getElementById("memInfo").textContent = s.ram_used + " / " + s.ram_total + " GB";
      document.getElementById("gpuVal").textContent = s.gpu_pct !== null ? (s.gpu_pct + "%") : "N/A";
      document.getElementById("gpuTemp").textContent = s.gpu_temp !== null ? (s.gpu_temp + "°C · " + (s.gpu_name || "GPU")) : (s.gpu_name || "Integrated");
      document.getElementById("diskVal").textContent = Math.round(s.disk_pct || 0) + "%";
      document.getElementById("diskInfo").textContent = s.disk_free + " GB free";

      const cpuPts = toPoints(s.cpu_hist);
      document.getElementById("cpuLine").setAttribute("points", cpuPts);
      document.getElementById("cpuArea").setAttribute("points", `0,60 ${cpuPts} 460,60`);
      document.getElementById("ramLine").setAttribute("points", toPoints(s.ram_hist));

      const pill = document.getElementById("statusPill");
      const dot = document.getElementById("dot");
      const btn = document.getElementById("btnToggle").querySelector("span");
      if (s.full_control) {
        pill.textContent = "ACTIVE"; pill.classList.remove("paused"); dot.classList.remove("paused"); btn.textContent = "Pause Control";
      } else {
        pill.textContent = "PAUSED"; pill.classList.add("paused"); dot.classList.add("paused"); btn.textContent = "Resume Control";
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
        self._cpu_hist: Deque[float] = deque([0.0] * 30, maxlen=30)
        self._ram_hist: Deque[float] = deque([0.0] * 30, maxlen=30)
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
                        name = parts[2].replace("NVIDIA GeForce ", "")[:14]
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
        from vps.instance_lock import spawn_detached_no_window
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "run-app", "ai_browser", self.endpoint, self.state_file]
        else:
            cmd = [sys.executable, os.path.join(_THIS_DIR, "ai_browser.py"), self.endpoint, self.state_file]
        spawn_detached_no_window(cmd)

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
    from vps.instance_lock import acquire_single_instance
    acquire_single_instance("device_agent", replace=True)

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
        width=520,
        height=356,
        frameless=True,
        on_top=True,
        easy_drag=True,
        resizable=False,
        background_color="#fafafa",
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
