"""KeevGO Device Agent Floating Tab — WebView2 Glassmorphism HUD.

Replaces legacy tkinter UI with a GPU-accelerated, frameless always-on-top
WebView2 widget showing live CPU/RAM heartbeat sparklines, Master/VPS relay
status, full-control toggle, and instant AI Browser launch.
"""

from __future__ import annotations

from collections import deque
import json
import os
import platform
import subprocess
import sys
import threading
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
<title>KeevGO Agent</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; }
  html, body {
    width: 100%; height: 100%;
    background: #05070d;
    color: #f3f6fc;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    overflow: hidden;
  }
  .card {
    width: 100%; height: 100%;
    padding: 13px 15px;
    background: radial-gradient(circle at 15% 0%, rgba(16,185,129,0.14), transparent 55%),
                radial-gradient(circle at 90% 100%, rgba(56,189,248,0.14), transparent 55%),
                #060911;
    border: 1px solid rgba(56, 189, 248, 0.28);
    border-radius: 12px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  .header {
    display: flex; align-items: center; justify-content: space-between;
    -webkit-app-region: drag;
    cursor: move;
  }
  .brand { display: flex; align-items: center; gap: 8px; }
  .pulse {
    width: 9px; height: 9px; border-radius: 50%;
    background: #10b981;
    box-shadow: 0 0 10px #10b981;
    animation: beat 1.6s ease-in-out infinite;
  }
  .pulse.paused { background: #f59e0b; box-shadow: 0 0 10px #f59e0b; animation: none; }
  @keyframes beat { 0%,100% { transform: scale(1); opacity: 1; } 50% { transform: scale(1.35); opacity: 0.65; } }
  .title { font-size: 13px; font-weight: 700; letter-spacing: 0.3px; }
  .sub { font-size: 10px; color: #7e8da6; max-width: 185px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .pill {
    font-size: 10px; font-weight: 700; padding: 3px 8px; border-radius: 999px;
    background: rgba(16,185,129,0.14); color: #34d399; border: 1px solid rgba(16,185,129,0.35);
    -webkit-app-region: no-drag;
  }
  .pill.paused { background: rgba(245,158,11,0.14); color: #fbbf24; border-color: rgba(245,158,11,0.35); }
  .metrics {
    display: grid; grid-template-columns: 1fr 1fr; gap: 8px;
    margin-top: 4px;
  }
  .metric-box {
    background: rgba(255,255,255,0.03);
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 8px; padding: 6px 9px;
  }
  .m-label { font-size: 10px; color: #8392ab; display: flex; justify-content: space-between; }
  .m-val { font-size: 14px; font-weight: 700; color: #e2e8f0; margin-top: 2px; }
  .spark-wrap {
    margin-top: 5px;
    background: rgba(255,255,255,0.025);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 8px;
    padding: 4px 6px;
    height: 44px;
  }
  svg { width: 100%; height: 100%; display: block; }
  .actions {
    display: flex; gap: 6px; margin-top: 6px;
    -webkit-app-region: no-drag;
  }
  button {
    flex: 1;
    border: 1px solid rgba(255,255,255,0.1);
    background: rgba(255,255,255,0.05);
    color: #e2e8f0;
    border-radius: 7px;
    padding: 6px 8px;
    font-size: 11px; font-weight: 600;
    cursor: pointer;
    transition: background 0.15s, border-color 0.15s;
  }
  button:hover { background: rgba(56,189,248,0.14); border-color: rgba(56,189,248,0.4); }
  button.primary { background: rgba(14,165,233,0.18); border-color: rgba(56,189,248,0.45); color: #7dd3fc; }
  button.danger:hover { background: rgba(239,68,68,0.18); border-color: rgba(239,68,68,0.45); color: #fca5a5; }
</style>
</head>
<body>
<div class="card">
  <div class="header">
    <div class="brand">
      <div id="pulse" class="pulse"></div>
      <div>
        <div class="title" id="nodeName">KeevGO Node</div>
        <div class="sub" id="endpointText">Connecting...</div>
      </div>
    </div>
    <div id="statusPill" class="pill">ACTIVE</div>
  </div>

  <div class="metrics">
    <div class="metric-box">
      <div class="m-label"><span>CPU Load</span><span id="coresTxt">--</span></div>
      <div class="m-val" id="cpuVal">0.0%</div>
    </div>
    <div class="metric-box">
      <div class="m-label"><span>Memory</span><span id="memInfo">--</span></div>
      <div class="m-val" id="ramVal">0.0%</div>
    </div>
  </div>

  <div class="spark-wrap">
    <svg viewBox="0 0 300 36" preserveAspectRatio="none">
      <polyline id="cpuLine" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" points="0,34 300,34" />
      <polyline id="ramLine" fill="none" stroke="#10b981" stroke-width="1.5" stroke-dasharray="3 2" points="0,34 300,34" />
    </svg>
  </div>

  <div class="actions">
    <button id="btnToggle" onclick="toggleControl()">Pause</button>
    <button class="primary" onclick="openBrowser()">AI Browser</button>
    <button onclick="minimizeTab()">Hide</button>
    <button class="danger" onclick="disconnectNode()">Disconnect</button>
  </div>
</div>

<script>
  function toPoints(arr) {
    if (!arr || arr.length < 2) return "0,34 300,34";
    const step = 300 / (arr.length - 1);
    return arr.map((v, i) => `${(i * step).toFixed(1)},${(34 - (Math.min(100, Math.max(0, v)) * 0.30)).toFixed(1)}`).join(" ");
  }

  async function refresh() {
    try {
      if (!window.pywebview || !window.pywebview.api) return;
      const s = await window.pywebview.api.get_telemetry();
      document.getElementById("nodeName").textContent = s.node_name || "KeevGO Node";
      document.getElementById("endpointText").textContent = s.endpoint || "Global Relay";
      document.getElementById("cpuVal").textContent = s.cpu.toFixed(1) + "%";
      document.getElementById("ramVal").textContent = s.ram.toFixed(1) + "%";
      document.getElementById("coresTxt").textContent = s.cores + "c";
      document.getElementById("memInfo").textContent = s.ram_used + "/" + s.ram_total + " GB";
      document.getElementById("cpuLine").setAttribute("points", toPoints(s.cpu_hist));
      document.getElementById("ramLine").setAttribute("points", toPoints(s.ram_hist));

      const pill = document.getElementById("statusPill");
      const pulse = document.getElementById("pulse");
      const btn = document.getElementById("btnToggle");
      if (s.full_control) {
        pill.textContent = "ACTIVE";
        pill.classList.remove("paused");
        pulse.classList.remove("paused");
        btn.textContent = "Pause";
      } else {
        pill.textContent = "PAUSED";
        pill.classList.add("paused");
        pulse.classList.add("paused");
        btn.textContent = "Resume";
      }
    } catch (e) {}
  }

  async function toggleControl() {
    if (window.pywebview && window.pywebview.api) {
      await window.pywebview.api.toggle_control();
      refresh();
    }
  }
  async function openBrowser() {
    if (window.pywebview && window.pywebview.api) {
      await window.pywebview.api.launch_browser();
    }
  }
  async function minimizeTab() {
    if (window.pywebview && window.pywebview.api) {
      await window.pywebview.api.minimize();
    }
  }
  async function disconnectNode() {
    if (window.pywebview && window.pywebview.api) {
      await window.pywebview.api.disconnect();
    }
  }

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
        self.window = None
        self._cpu_hist: Deque[float] = deque([0.0] * 24, maxlen=24)
        self._ram_hist: Deque[float] = deque([0.0] * 24, maxlen=24)
        self._psutil = None
        try:
            import psutil  # type: ignore
            self._psutil = psutil
            psutil.cpu_percent(interval=None)
        except Exception:
            pass

    def get_telemetry(self) -> Dict[str, object]:
        cpu = 0.0
        ram = 0.0
        ram_used = 0.0
        ram_total = 0.0
        cores = os.cpu_count() or 2
        if self._psutil is not None:
            try:
                cpu = float(self._psutil.cpu_percent(interval=None))
                vm = self._psutil.virtual_memory()
                ram = float(vm.percent)
                ram_used = round(vm.used / (1024 ** 3), 1)
                ram_total = round(vm.total / (1024 ** 3), 1)
            except Exception:
                pass
        self._cpu_hist.append(cpu)
        self._ram_hist.append(ram)
        st = read_control_state(self.state_file)
        return {
            "node_name": platform.node(),
            "endpoint": self.endpoint,
            "cpu": cpu,
            "ram": ram,
            "ram_used": ram_used,
            "ram_total": ram_total,
            "cores": cores,
            "full_control": bool(st.get("full_control", True)),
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
        kwargs: Dict[str, object] = {}
        if os.name == "nt":
            kwargs["creationflags"] = 0x00000200 | 0x00000008
        subprocess.Popen(cmd, **kwargs)  # type: ignore[arg-type]

    def minimize(self) -> None:
        if self.window is not None:
            try:
                self.window.minimize()
            except Exception:
                pass

    def disconnect(self) -> None:
        write_control_state(self.state_file, False, node_name=platform.node(), disconnect=True)
        if self.window is not None:
            try:
                self.window.destroy()
            except Exception:
                pass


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
        "KeevGO Agent",
        html=_FLOATING_TAB_HTML,
        js_api=api,
        width=370,
        height=230,
        frameless=True,
        on_top=True,
        easy_drag=True,
        resizable=False,
        background_color="#05070d",
    )
    api.window = win

    def _watch_disconnect() -> None:
        while True:
            time.sleep(1.2)
            st = read_control_state(resolved_state)
            if st.get("disconnect"):
                try:
                    win.destroy()
                except Exception:
                    pass
                return

    threading.Thread(target=_watch_disconnect, daemon=True).start()
    webview.start()
    return 0


def main() -> int:
    endpoint = sys.argv[1] if len(sys.argv) > 1 else "Global Relay"
    state_file = sys.argv[2] if len(sys.argv) > 2 else None
    return run_device_tab(endpoint=endpoint, state_file=state_file)


if __name__ == "__main__":
    sys.exit(main())
