"""KeevGO Hybrid AI Browser + Unified Search System (WebView2 / EdgeChromium).

Replaces legacy tkinter UI with a GPU-accelerated WebView2 browser featuring:
- Docked persistent navigation, search engine selector (DuckDuckGo / Google / Bing),
  and AI/OS command bar that stays available across all external websites.
- Built-in KeevGO Search & AI Command Home page.
- Direct integration with HybridExecutor for browser & OS automation.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.parse
from typing import Any, Dict, Optional

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT_DIR = os.path.abspath(os.path.join(_THIS_DIR, ".."))
for _p in (_THIS_DIR, _ROOT_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from worker.hybrid_executor import HybridExecutor, TaskRequest
except Exception:
    try:
        from hybrid_executor import HybridExecutor, TaskRequest  # type: ignore
    except Exception:
        HybridExecutor = None  # type: ignore
        TaskRequest = None  # type: ignore


def resolve_logo_paths() -> tuple[str, str]:
    """Locate KeevGO icon.ico and icon.png in deployed dir or repo assets/."""
    candidates = [_THIS_DIR, os.path.join(_ROOT_DIR, "assets")]
    ico = ""
    png = ""
    for base in candidates:
        p_ico = os.path.join(base, "icon.ico")
        p_png = os.path.join(base, "icon.png")
        if not ico and os.path.isfile(p_ico):
            ico = p_ico
        if not png and os.path.isfile(p_png):
            png = p_png
    return ico, png


_SEARCH_ENGINES: Dict[str, str] = {
    "duckduckgo": "https://duckduckgo.com/?q={q}",
    "google": "https://www.google.com/search?q={q}",
    "bing": "https://www.bing.com/search?q={q}",
}


def resolve_navigation_target(raw: str, engine: str = "duckduckgo") -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    if text.startswith(("http://", "https://")):
        return text
    if " " not in text and "." in text and not text.startswith("."):
        return f"https://{text}"
    tpl = _SEARCH_ENGINES.get(engine, _SEARCH_ENGINES["duckduckgo"])
    return tpl.format(q=urllib.parse.quote_plus(text))


_TOOLBAR_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 100%; height: 100%;
    background: #070b14;
    color: #e2e8f0;
    font-family: "Segoe UI", -apple-system, sans-serif;
    overflow: hidden;
  }
  .bar {
    height: 100%; width: 100%;
    display: flex; align-items: center; gap: 8px;
    padding: 0 12px;
    border-bottom: 1px solid rgba(56, 189, 248, 0.25);
    background: linear-gradient(90deg, #070b14 0%, #0b1222 100%);
  }
  .brand {
    font-size: 12px; font-weight: 800; color: #38bdf8;
    letter-spacing: 0.4px; white-space: nowrap;
    -webkit-app-region: drag; cursor: move; padding: 6px 4px;
  }
  button.nav {
    width: 30px; height: 30px; border-radius: 7px;
    border: 1px solid rgba(255,255,255,0.1);
    background: rgba(255,255,255,0.04);
    color: #cbd5e1; font-size: 13px; cursor: pointer;
  }
  button.nav:hover { background: rgba(56,189,248,0.16); color: #fff; }
  select, input {
    height: 32px; border-radius: 8px;
    border: 1px solid rgba(255,255,255,0.12);
    background: #0d1526; color: #f8fafc;
    padding: 0 10px; font-size: 12px; outline: none;
  }
  input:focus { border-color: #38bdf8; }
  #urlBox { flex: 1.5; min-width: 240px; }
  #aiBox { flex: 1; min-width: 180px; border-color: rgba(16,185,129,0.3); }
  button.go {
    height: 32px; padding: 0 12px; border-radius: 8px;
    border: 1px solid rgba(56,189,248,0.45);
    background: rgba(14,165,233,0.2);
    color: #7dd3fc; font-size: 12px; font-weight: 600; cursor: pointer;
  }
  button.ai {
    height: 32px; padding: 0 12px; border-radius: 8px;
    border: 1px solid rgba(16,185,129,0.45);
    background: rgba(16,185,129,0.2);
    color: #6ee7b7; font-size: 12px; font-weight: 600; cursor: pointer;
  }
  .ep { font-size: 11px; color: #64748b; white-space: nowrap; }
</style>
</head>
<body>
<div class="bar">
  <div class="brand">KeevGO Browser</div>
  <button class="nav" title="Back" onclick="nav('back')">&#9664;</button>
  <button class="nav" title="Forward" onclick="nav('forward')">&#9654;</button>
  <button class="nav" title="Reload" onclick="nav('reload')">&#8635;</button>
  <button class="nav" title="Home" onclick="nav('home')">&#8962;</button>
  <select id="engine">
    <option value="duckduckgo">DuckDuckGo</option>
    <option value="google">Google</option>
    <option value="bing">Bing</option>
  </select>
  <input id="urlBox" placeholder="Search the web or enter URL (e.g. github.com)..." onkeydown="if(event.key==='Enter') goUrl()" />
  <button class="go" onclick="goUrl()">Go</button>
  <input id="aiBox" placeholder="Run AI / OS command (e.g. shell: dir)..." onkeydown="if(event.key==='Enter') runAi()" />
  <button class="ai" onclick="runAi()">Run</button>
  <div class="ep" id="epLabel">Connected</div>
</div>
<script>
  async function nav(action) {
    if (window.pywebview?.api) await window.pywebview.api.nav_action(action);
  }
  async function goUrl() {
    const q = document.getElementById("urlBox").value;
    const eng = document.getElementById("engine").value;
    if (window.pywebview?.api) await window.pywebview.api.navigate(q, eng);
  }
  async function runAi() {
    const cmd = document.getElementById("aiBox").value;
    if (!cmd.trim() || !window.pywebview?.api) return;
    await window.pywebview.api.run_command(cmd);
  }
  window.addEventListener("pywebviewready", async () => {
    if (window.pywebview?.api) {
      const info = await window.pywebview.api.get_info();
      document.getElementById("epLabel").textContent = info.endpoint || "Global Relay";
    }
  });
</script>
</body>
</html>
"""


_HOME_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>KeevGO Search & AI Browser</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    min-height: 100vh;
    background: radial-gradient(circle at 20% 15%, rgba(14,165,233,0.16), transparent 45%),
                radial-gradient(circle at 80% 80%, rgba(16,185,129,0.14), transparent 45%),
                #050811;
    color: #f1f5f9;
    font-family: "Segoe UI", -apple-system, sans-serif;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    padding: 32px;
  }
  h1 { font-size: 32px; font-weight: 800; letter-spacing: -0.5px; margin-bottom: 8px; }
  p.sub { color: #94a3b8; font-size: 14px; margin-bottom: 28px; }
  .search-card {
    width: 100%; max-width: 720px;
    background: rgba(15, 23, 42, 0.72);
    border: 1px solid rgba(56, 189, 248, 0.28);
    border-radius: 16px; padding: 18px;
    box-shadow: 0 20px 50px rgba(0,0,0,0.45);
  }
  .row { display: flex; gap: 10px; }
  input, select {
    height: 44px; border-radius: 10px;
    border: 1px solid rgba(255,255,255,0.12);
    background: #080d1a; color: #f8fafc;
    padding: 0 14px; font-size: 14px; outline: none;
  }
  input { flex: 1; }
  input:focus { border-color: #38bdf8; }
  button {
    height: 44px; padding: 0 20px; border-radius: 10px; border: none;
    background: linear-gradient(135deg, #0284c7, #10b981);
    color: #fff; font-weight: 700; font-size: 14px; cursor: pointer;
  }
  .links {
    display: flex; flex-wrap: wrap; gap: 10px; margin-top: 18px;
  }
  .chip {
    padding: 8px 14px; border-radius: 999px;
    background: rgba(255,255,255,0.05);
    border: 1px solid rgba(255,255,255,0.1);
    color: #cbd5e1; font-size: 12px; cursor: pointer;
  }
  .chip:hover { border-color: #38bdf8; color: #fff; }
  #output {
    width: 100%; max-width: 720px; margin-top: 18px;
    background: #070b14; border: 1px solid rgba(255,255,255,0.08);
    border-radius: 12px; padding: 14px; font-family: Consolas, monospace;
    font-size: 12px; color: #a7f3d0; min-height: 76px; white-space: pre-wrap;
    display: none;
  }
</style>
</head>
<body>
  <h1>KeevGO AI Browser</h1>
  <p class="sub">Chromium WebView2 Engine · Unified Search &amp; Remote Compute Execution</p>
  <div class="search-card">
    <div class="row">
      <select id="eng">
        <option value="duckduckgo">DuckDuckGo</option>
        <option value="google">Google</option>
        <option value="bing">Bing</option>
      </select>
      <input id="q" placeholder="Search anything or enter a URL..." onkeydown="if(event.key==='Enter') doSearch()" />
      <button onclick="doSearch()">Search</button>
    </div>
    <div class="links">
      <div class="chip" onclick="openUrl('https://duckduckgo.com')">DuckDuckGo</div>
      <div class="chip" onclick="openUrl('https://www.google.com')">Google</div>
      <div class="chip" onclick="openUrl('https://github.com')">GitHub</div>
      <div class="chip" onclick="openUrl('https://news.ycombinator.com')">Hacker News</div>
      <div class="chip" onclick="openUrl('https://www.youtube.com')">YouTube</div>
    </div>
  </div>
  <pre id="output"></pre>
<script>
  async function doSearch() {
    const q = document.getElementById("q").value;
    const eng = document.getElementById("eng").value;
    if (window.pywebview?.api) await window.pywebview.api.navigate(q, eng);
  }
  async function openUrl(u) {
    if (window.pywebview?.api) await window.pywebview.api.navigate(u, "duckduckgo");
  }
  window.showExecOutput = function(txt) {
    const el = document.getElementById("output");
    el.style.display = "block";
    el.textContent = txt;
  };
</script>
</body>
</html>
"""


class _BrowserAPI:
    def __init__(self, endpoint: str, state_file: str):
        self.endpoint = endpoint
        self.state_file = state_file
        self.main_win = None
        self.toolbar_win = None
        self._history: list[str] = []
        self._executor = HybridExecutor() if HybridExecutor else None

    def get_info(self) -> Dict[str, str]:
        return {"endpoint": self.endpoint}

    def navigate(self, raw: str, engine: str = "duckduckgo") -> str:
        url = resolve_navigation_target(raw, engine)
        if not url or self.main_win is None:
            return ""
        self._history.append(url)
        self.main_win.load_url(url)
        return url

    def nav_action(self, action: str) -> None:
        if self.main_win is None:
            return
        if action == "home":
            self.main_win.load_html(_HOME_HTML)
        elif action == "reload":
            self.main_win.evaluate_js("location.reload()")
        elif action == "back":
            self.main_win.evaluate_js("history.back()")
        elif action == "forward":
            self.main_win.evaluate_js("history.forward()")

    def run_command(self, cmd: str) -> str:
        text = (cmd or "").strip()
        if not text:
            return ""
        if text.startswith("http://") or text.startswith("https://"):
            return self.navigate(text)
        if self._executor is None or TaskRequest is None:
            return "HybridExecutor unavailable"

        action = "shell.exec"
        args: Dict[str, Any] = {"command": text}
        if text.startswith("search:"):
            q = text.split(":", 1)[1].strip()
            return self.navigate(q, "duckduckgo")
        if text.startswith("shell:"):
            args = {"command": text.split(":", 1)[1].strip()}

        req = TaskRequest(
            task_id=f"br-{int(time.time() * 1000)}",
            action=action,
            arguments=args,
            approved=True,
        )
        res = self._executor.execute(req)
        out = (res.stdout or res.stderr or res.result or "").strip()
        if self.main_win is not None:
            try:
                safe = json.dumps(out[:3000])
                self.main_win.evaluate_js(f"window.showExecOutput && window.showExecOutput({safe})")
            except Exception:
                pass
        return out


def run_ai_browser(endpoint: str = "Global Relay", state_file: Optional[str] = None) -> int:
    resolved_state = state_file or os.path.join(os.path.expanduser("~"), ".keevgo", "control_state.json")
    try:
        import webview  # type: ignore
    except Exception:
        print(f"[KeevGO Browser] pywebview unavailable; cannot open GUI.", flush=True)
        return 1

    api = _BrowserAPI(endpoint=endpoint, state_file=resolved_state)
    toolbar = webview.create_window(
        "KeevGO Browser Controls",
        html=_TOOLBAR_HTML,
        js_api=api,
        width=1240,
        height=56,
        x=80,
        y=32,
        frameless=True,
        on_top=True,
        resizable=False,
        background_color="#070b14",
    )
    main_win = webview.create_window(
        "KeevGO AI Browser",
        html=_HOME_HTML,
        js_api=api,
        width=1240,
        height=760,
        x=80,
        y=92,
        background_color="#050811",
    )
    api.toolbar_win = toolbar
    api.main_win = main_win

    def _on_closed() -> None:
        try:
            toolbar.destroy()
        except Exception:
            pass

    main_win.events.closed += _on_closed
    webview.start()
    return 0


def main() -> int:
    endpoint = sys.argv[1] if len(sys.argv) > 1 else "Global Relay"
    state_file = sys.argv[2] if len(sys.argv) > 2 else None
    return run_ai_browser(endpoint=endpoint, state_file=state_file)


if __name__ == "__main__":
    sys.exit(main())
