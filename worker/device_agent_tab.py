"""KeevGO Device Agent Floating Tab — Matches KeevGO Obsidian Dashboard Theme.

GPU-accelerated frameless WebView2 HUD with live CPU/RAM/Disk telemetry,
smooth sparkline graph, Close (×) & Minimize (—) window controls,
Master/VPS relay status, and one-click AI Browser launch.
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
<title>KeevGO Node HUD</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; user-select: none; }
  html, body {
    width: 100%; height: 100%;
    background: #07090f;
    color: #f3f6fc;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    overflow: hidden;
  }
  .shell {
    width: 100%; height: 100%;
    padding: 12px 14px;
    background: #07090f;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 12px;
    display: flex; flex-direction: column; justify-content: space-between; gap: 8px;
  }
  .topbar {
    display: flex; align-items: center; justify-content: space-between;
    -webkit-app-region: drag; cursor: move;
  }
  .brand { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .logo-badge {
    width: 24px; height: 24px; border-radius: 7px;
    background: rgba(56, 189, 248, 0.12);
    border: 1px solid rgba(56, 189, 248, 0.32);
    display: flex; align-items: center; justify-content: center;
    color: #38bdf8; font-size: 12px; font-weight: 800; flex-shrink: 0;
  }
  .title-wrap { min-width: 0; }
  .title { font-size: 12.5px; font-weight: 700; color: #f8fafc; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .sub { font-size: 10px; color: #64748b; display: flex; align-items: center; gap: 5px; }
  .dot {
    width: 7px; height: 7px; border-radius: 50%; background: #10b981;
    box-shadow: 0 0 8px #10b981; display: inline-block;
  }
  .dot.paused { background: #f59e0b; box-shadow: 0 0 8px #f59e0b; }
  .win-ctrls { display: flex; align-items: center; gap: 5px; -webkit-app-region: no-drag; }
  .pill {
    font-size: 9.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px;
    background: rgba(16,185,129,0.12); color: #34d399; border: 1px solid rgba(16,185,129,0.32);
  }
  .pill.paused { background: rgba(245,158,11,0.12); color: #fbbf24; border-color: rgba(245,158,11,0.32); }
  .icon-btn {
    width: 22px; height: 22px; border-radius: 6px;
    border: 1px solid rgba(255,255,255,0.08);
    background: rgba(255,255,255,0.04);
    color: #94a3b8; font-size: 12px; line-height: 1;
    cursor: pointer; display: flex; align-items: center; justify-content: center;
  }
  .icon-btn:hover { background: rgba(255,255,255,0.1); color: #f8fafc; }
  .icon-btn.close:hover { background: rgba(239,68,68,0.22); border-color: rgba(239,68,68,0.45); color: #fca5a5; }
  .stats-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 7px; }
  .stat-card {
    background: #0d111a;
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 8px; padding: 7px 9px;
  }
  .s-lbl { font-size: 9.5px; color: #64748b; display: flex; justify-content: space-between; }
  .s-val { font-size: 14px; font-weight: 700; color: #f1f5f9; margin-top: 2px; }
  .s-val.cpu { color: #38bdf8; }
  .s-val.ram { color: #10b981; }
  .s-val.disk { color: #a78bfa; }
  .chart-card {
    background: #0d111a;
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 8px; padding: 5px 8px; height: 48px;
  }
  svg { width: 100%; height: 100%; display: block; }
  .actions { display: flex; gap: 6px; -webkit-app-region: no-drag; }
  .btn {
    flex: 1; height: 28px;
    border: 1px solid rgba(255,255,255,0.09);
    background: #0d111a; color: #cbd5e1;
    border-radius: 7px; font-size: 11px; font-weight: 600;
    cursor: pointer; transition: all 0.15s;
  }
  .btn:hover { background: #131a27; border-color: rgba(255,255,255,0.2); color: #fff; }
  .btn.browser { background: rgba(245,158,11,0.12); border-color: rgba(245,158,11,0.35); color: #fbbf24; }
  .btn.browser:hover { background: rgba(245,158,11,0.22); }
  .btn.danger { color: #f87171; }
  .btn.danger:hover { background: rgba(239,68,68,0.16); border-color: rgba(239,68,68,0.45); }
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
      <button class="icon-btn close" title="Close HUD (keeps daemon online)" onclick="closeTab()">&#10005;</button>
    </div>
  </div>

  <div class="stats-grid">
    <div class="stat-card">
      <div class="s-lbl"><span>CPU</span><span id="coresTxt">--</span></div>
      <div class="s-val cpu" id="cpuVal">0.0%</div>
    </div>
    <div class="stat-card">
      <div class="s-lbl"><span>RAM</span><span id="memInfo">--</span></div>
      <div class="s-val ram" id="ramVal">0.0%</div>
    </div>
    <div class="stat-card">
      <div class="s-lbl"><span>DISK</span><span id="diskInfo">--</span></div>
      <div class="s-val disk" id="diskVal">0%</div>
    </div>
  </div>

  <div class="chart-card">
    <svg viewBox="0 0 320 36" preserveAspectRatio="none">
      <polyline id="cpuLine" fill="none" stroke="#38bdf8" stroke-width="2" stroke-linecap="round" points="0,34 320,34" />
      <polyline id="ramLine" fill="none" stroke="#10b981" stroke-width="1.6" points="0,34 320,34" />
    </svg>
  </div>

  <div class="actions">
    <button class="btn" id="btnToggle" onclick="toggleControl()">Pause</button>
    <button class="btn browser" onclick="openBrowser()">AI Browser</button>
    <button class="btn danger" onclick="disconnectNode()">Disconnect</button>
  </div>
</div>

<script>
  function toPoints(arr) {
    if (!arr || arr.length < 2) return "0,34 320,34";
    const step = 320 / (arr.length - 1);
    return arr.map((v, i) => `${(i * step).toFixed(1)},${(34 - (Math.min(100, Math.max(0, v)) * 0.30)).toFixed(1)}`).join(" ");
  }

  async function refresh() {
    try {
      if (!window.pywebview?.api) return;
      const s = await window.pywebview.api.get_telemetry();
      document.getElementById("nodeName").textContent = s.node_name || "KeevGO Node";
      document.getElementById("endpointText").textContent = s.endpoint || "Global Relay";
      document.getElementById("cpuVal").textContent = s.cpu.toFixed(1) + "%";
      document.getElementById("ramVal").textContent = s.ram.toFixed(1) + "%";
      document.getElementById("diskVal").textContent = Math.round(s.disk_pct || 0) + "%";
      document.getElementById("coresTxt").textContent = s.cores + "C";
      document.getElementById("memInfo").textContent = s.ram_used + "/" + s.ram_total + "G";
      document.getElementById("diskInfo").textContent = s.disk_free + "G free";
      document.getElementById("cpuLine").setAttribute("points", toPoints(s.cpu_hist));
      document.getElementById("ramLine").setAttribute("points", toPoints(s.ram_hist));

      const pill = document.getElementById("statusPill");
      const dot = document.getElementById("dot");
      const btn = document.getElementById("btnToggle");
      if (s.full_control) {
        pill.textContent = "ACTIVE"; pill.classList.remove("paused"); dot.classList.remove("paused"); btn.textContent = "Pause";
      } else {
        pill.textContent = "PAUSED"; pill.classList.add("paused"); dot.classList.add("paused"); btn.textContent = "Resume";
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
        self.window = None
        self._cpu_hist: Deque[float] = deque([0.0] * 24, maxlen=24)
        self._ram_hist: Deque[float] = deque([0.0] * 24, maxlen=24)
        self._psutil = None
        self._cpu_primed = False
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
        disk_pct = 0.0
        disk_free = 0.0
        cores = os.cpu_count() or 2
        if self._psutil is not None:
            try:
                if not self._cpu_primed:
                    time.sleep(0.06)
                    self._cpu_primed = True
                cpu = float(self._psutil.cpu_percent(interval=None))
                vm = self._psutil.virtual_memory()
                ram = float(vm.percent)
                ram_used = round(vm.used / (1024 ** 3), 1)
                ram_total = round(vm.total / (1024 ** 3), 1)
                du = self._psutil.disk_usage(os.path.splitdrive(os.getcwd())[0] + "\\" if os.name == "nt" else "/")
                disk_pct = float(du.percent)
                disk_free = round(du.free / (1024 ** 3), 0)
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
            "disk_pct": disk_pct,
            "disk_free": int(disk_free),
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

    def close_window(self) -> None:
        if self.window is not None:
            try:
                self.window.destroy()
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
        width=392,
        height=242,
        frameless=True,
        on_top=True,
        easy_drag=True,
        resizable=False,
        background_color="#07090f",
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
