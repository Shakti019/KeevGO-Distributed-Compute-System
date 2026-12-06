"""KeevGO Hybrid AI Browser + Unified Search & Command Console (White Glassmorphism).

Thread-safe WebView2 UI matching KeevGO White Mode:
- Never calls webview.create_window from background threads (zero WinForms deadlock).
- Runs web search & OS/AI commands asynchronously so the UI never freezes or white-screens.
- Opens external URLs cleanly in Edge App Mode / default browser.
"""

from __future__ import annotations

import html as _html
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from typing import Any, Dict, List, Optional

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


def _is_direct_url(raw: str) -> bool:
    t = (raw or "").strip()
    return t.startswith(("http://", "https://")) or (" " not in t and "." in t and not t.startswith("."))


def _fetch_ddg_results(query: str, limit: int = 8) -> List[Dict[str, str]]:
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = resp.read().decode("utf-8", errors="replace")

    results: List[Dict[str, str]] = []
    blocks = re.findall(
        r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?'
        r'(?:<a[^>]*class="result__snippet"[^>]*>(.*?)</a>)?',
        body,
        flags=re.DOTALL | re.IGNORECASE,
    )
    for href, raw_title, raw_snip in blocks:
        title = _html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
        snip = _html.unescape(re.sub(r"<[^>]+>", "", raw_snip or "")).strip()
        clean_url = href
        if "uddg=" in href:
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
            if qs.get("uddg"):
                clean_url = qs["uddg"][0]
        if title and clean_url.startswith(("http://", "https://")):
            results.append({"title": title, "url": clean_url, "snippet": snip})
        if len(results) >= limit:
            break
    return results


_BROWSER_UI_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>KeevGO AI Browser</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 100%; height: 100%;
    background: #eef4fb;
    color: #0f172a;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    overflow: hidden;
  }
  .app {
    display: flex; flex-direction: column; width: 100%; height: 100%;
    background-color: #fafafa;
    background-image:
      radial-gradient(circle at 0% 20%, rgba(167, 243, 208, 0.24) 0%, transparent 40%),
      radial-gradient(circle at 100% 15%, rgba(191, 219, 254, 0.26) 0%, transparent 40%);
  }
  .topbar {
    height: 58px; padding: 0 18px;
    background: rgba(255, 255, 255, 0.80);
    backdrop-filter: blur(14px);
    border-bottom: 1px solid rgba(15, 23, 42, 0.08);
    display: flex; align-items: center; gap: 10px;
  }
  .brand { display: flex; align-items: center; gap: 9px; margin-right: 4px; }
  .badge {
    width: 30px; height: 30px; border-radius: 9px;
    background: linear-gradient(135deg, #0284c7, #10b981);
    color: #fff; font-weight: 800; font-size: 13px;
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 3px 10px rgba(2,132,199,0.22);
  }
  .brand-name { font-size: 13.5px; font-weight: 700; color: #0f172a; }
  .brand-sub { font-size: 10px; color: #64748b; }
  .pill {
    font-size: 10px; font-weight: 700; padding: 4px 10px; border-radius: 999px;
    background: rgba(16,185,129,0.14); border: 1px solid rgba(16,185,129,0.30); color: #047857;
    white-space: nowrap;
  }
  .stats-pill {
    font-size: 11px; font-weight: 600; padding: 5px 11px; border-radius: 999px;
    background: rgba(255,255,255,0.85); border: 1px solid rgba(15,23,42,0.08); color: #334155;
    white-space: nowrap;
  }
  .search-wrap { flex: 1; display: flex; gap: 8px; }
  select, input {
    height: 36px; border-radius: 10px;
    border: 1px solid rgba(15, 23, 42, 0.12);
    background: rgba(255, 255, 255, 0.92); color: #0f172a;
    padding: 0 12px; font-size: 12.5px; outline: none;
  }
  input:focus { border-color: #0284c7; box-shadow: 0 0 0 3px rgba(2,132,199,0.12); }
  #queryInput { flex: 1; }
  .btn {
    height: 36px; padding: 0 14px; border-radius: 10px;
    border: 1px solid rgba(15, 23, 42, 0.10);
    background: rgba(255, 255, 255, 0.90); color: #0f172a;
    font-size: 12px; font-weight: 600; cursor: pointer;
    transition: all 0.15s; white-space: nowrap;
  }
  .btn:hover { background: #ffffff; border-color: rgba(15, 23, 42, 0.25); }
  .btn.primary { background: linear-gradient(135deg, #0284c7, #0ea5e9); border: none; color: #ffffff; }
  .btn.exec { background: linear-gradient(135deg, #059669, #10b981); border: none; color: #ffffff; }
  .main {
    flex: 1; display: grid; grid-template-columns: 1.45fr 1fr; gap: 14px;
    padding: 14px 18px; overflow: hidden;
  }
  .panel {
    background: rgba(255, 255, 255, 0.78);
    backdrop-filter: blur(14px);
    border: 1px solid rgba(15, 23, 42, 0.08);
    border-radius: 14px; display: flex; flex-direction: column; overflow: hidden;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.05);
  }
  .panel-hdr {
    padding: 12px 15px;
    border-bottom: 1px solid rgba(15, 23, 42, 0.07);
    display: flex; align-items: center; justify-content: space-between;
    font-size: 12.5px; font-weight: 700; color: #0f172a;
  }
  .panel-body { flex: 1; padding: 13px 15px; overflow-y: auto; }
  .chips { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 12px; }
  .chip {
    padding: 6px 12px; border-radius: 999px;
    background: rgba(255,255,255,0.85); border: 1px solid rgba(15,23,42,0.10);
    color: #334155; font-size: 11.5px; font-weight: 600; cursor: pointer;
  }
  .chip:hover { border-color: #0284c7; color: #0284c7; background: #ffffff; }
  .res-card {
    background: rgba(255,255,255,0.88); border: 1px solid rgba(15,23,42,0.08);
    border-radius: 11px; padding: 11px 13px; margin-bottom: 9px;
    cursor: pointer; transition: all 0.15s;
  }
  .res-card:hover { border-color: #0284c7; transform: translateY(-1px); box-shadow: 0 4px 12px rgba(2,132,199,0.08); }
  .res-title { font-size: 13px; font-weight: 700; color: #0369a1; margin-bottom: 3px; }
  .res-url { font-size: 10.5px; color: #059669; margin-bottom: 4px; word-break: break-all; }
  .res-snip { font-size: 12px; color: #475569; line-height: 1.45; }
  .cmd-row { display: flex; gap: 8px; margin-bottom: 10px; }
  #cmdInput { flex: 1; }
  pre#cmdOut {
    flex: 1; background: rgba(248, 250, 252, 0.92);
    border: 1px solid rgba(15, 23, 42, 0.09);
    border-radius: 10px; padding: 12px;
    font-family: Consolas, monospace; font-size: 11.5px;
    color: #0f172a; white-space: pre-wrap; word-break: break-word;
    overflow-y: auto; min-height: 180px;
  }
  .muted { color: #64748b; font-size: 12px; }
  .spinner { color: #0284c7; font-size: 12px; font-weight: 600; }
</style>
</head>
<body>
<div class="app">
  <div class="topbar">
    <div class="brand">
      <div class="badge">K</div>
      <div>
        <div class="brand-name" id="nodeTitle">KeevGO AI Browser</div>
        <div class="brand-sub" id="epSub">Global Relay</div>
      </div>
    </div>
    <div class="pill">&#9679; ONLINE</div>
    <div class="stats-pill" id="sysStats">CPU -- · RAM --</div>

    <div class="search-wrap">
      <select id="engine">
        <option value="duckduckgo">DuckDuckGo</option>
        <option value="google">Google</option>
        <option value="bing">Bing</option>
      </select>
      <input id="queryInput" placeholder="Search the web or open URL (e.g. github.com)..." onkeydown="if(event.key==='Enter') doSearch()" />
      <button class="btn primary" onclick="doSearch()">&#128269; Search / Open</button>
    </div>
  </div>

  <div class="main">
    <div class="panel">
      <div class="panel-hdr">
        <span>&#127760; Web Search &amp; Live Browser</span>
        <span id="searchStatus" class="muted">Ready</span>
      </div>
      <div class="panel-body">
        <div class="chips">
          <div class="chip" onclick="openSite('https://duckduckgo.com')">DuckDuckGo</div>
          <div class="chip" onclick="openSite('https://www.google.com')">Google</div>
          <div class="chip" onclick="openSite('https://github.com')">GitHub</div>
          <div class="chip" onclick="openSite('https://news.ycombinator.com')">Hacker News</div>
          <div class="chip" onclick="openSite('https://www.youtube.com')">YouTube</div>
        </div>
        <div id="resultsBox">
          <div class="muted">Search any topic above to view instant results here, or click any card / enter a URL to open it in a dedicated Chromium browser window.</div>
        </div>
      </div>
    </div>

    <div class="panel">
      <div class="panel-hdr">
        <span>&#9889; Remote OS &amp; Command Console</span>
        <span id="cmdStatus" class="muted">Idle</span>
      </div>
      <div class="panel-body" style="display:flex; flex-direction:column;">
        <div class="cmd-row">
          <input id="cmdInput" placeholder="Run command (e.g. dir, ipconfig, python --version)..." onkeydown="if(event.key==='Enter') runCmd()" />
          <button class="btn exec" onclick="runCmd()">&#9654; Execute</button>
        </div>
        <pre id="cmdOut">Ready to execute commands asynchronously (zero UI freeze)...</pre>
      </div>
    </div>
  </div>
</div>

<script>
  function esc(s) {
    return String(s || "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
  }

  async function doSearch() {
    const q = document.getElementById("queryInput").value.trim();
    const eng = document.getElementById("engine").value;
    if (!q || !window.pywebview?.api) return;
    document.getElementById("searchStatus").innerHTML = '<span class="spinner">Searching...</span>';
    await window.pywebview.api.start_search(q, eng);
  }

  async function openSite(url) {
    if (!window.pywebview?.api) return;
    document.getElementById("searchStatus").innerHTML = '<span class="spinner">Opening browser...</span>';
    await window.pywebview.api.open_url_external(url);
  }

  async function runCmd() {
    const cmd = document.getElementById("cmdInput").value.trim();
    if (!cmd || !window.pywebview?.api) return;
    document.getElementById("cmdStatus").innerHTML = '<span class="spinner">Running...</span>';
    document.getElementById("cmdOut").textContent = "$ " + cmd + "\\nRunning asynchronously...";
    await window.pywebview.api.start_command(cmd);
  }

  async function pollState() {
    try {
      if (!window.pywebview?.api) return;
      const st = await window.pywebview.api.poll_state();
      document.getElementById("nodeTitle").textContent = st.node_name + " · AI Browser";
      document.getElementById("epSub").textContent = st.endpoint;
      document.getElementById("sysStats").textContent = `CPU ${st.cpu.toFixed(1)}% · RAM ${st.ram.toFixed(1)}%`;

      if (st.search_seq !== window._lastSearchSeq) {
        window._lastSearchSeq = st.search_seq;
        document.getElementById("searchStatus").textContent = st.search_status || "Ready";
        const box = document.getElementById("resultsBox");
        if (st.search_results && st.search_results.length > 0) {
          box.innerHTML = st.search_results.map(r =>
            `<div class="res-card" onclick="openSite('${esc(r.url).replace(/'/g, "\\'")}')">
              <div class="res-title">${esc(r.title)}</div>
              <div class="res-url">${esc(r.url)}</div>
              <div class="res-snip">${esc(r.snippet)}</div>
            </div>`
          ).join("");
        } else if (st.search_error) {
          box.innerHTML = `<div class="muted">${esc(st.search_error)}</div>`;
        }
      }

      if (st.cmd_seq !== window._lastCmdSeq) {
        window._lastCmdSeq = st.cmd_seq;
        document.getElementById("cmdStatus").textContent = st.cmd_status || "Done";
        if (st.cmd_output) {
          document.getElementById("cmdOut").textContent = st.cmd_output;
        }
      }
    } catch (e) {}
  }

  window.addEventListener("pywebviewready", () => {
    window._lastSearchSeq = -1;
    window._lastCmdSeq = -1;
    pollState();
    setInterval(pollState, 700);
  });
</script>
</body>
</html>
"""


class _BrowserAPI:
    def __init__(self, endpoint: str, state_file: str):
        self.endpoint = endpoint
        self.state_file = state_file
        self._main_win = None
        self._executor = HybridExecutor() if HybridExecutor else None
        self._lock = threading.Lock()
        self._search_seq = 0
        self._search_status = "Ready"
        self._search_error = ""
        self._search_results: List[Dict[str, str]] = []
        self._cmd_seq = 0
        self._cmd_status = "Idle"
        self._cmd_output = ""
        self._psutil = None
        self._cpu_primed = False
        try:
            import psutil  # type: ignore
            self._psutil = psutil
            psutil.cpu_percent(interval=None)
        except Exception:
            pass

    def poll_state(self) -> Dict[str, Any]:
        cpu = 0.0
        ram = 0.0
        if self._psutil is not None:
            try:
                if not self._cpu_primed:
                    time.sleep(0.04)
                    self._cpu_primed = True
                cpu = float(self._psutil.cpu_percent(interval=None))
                ram = float(self._psutil.virtual_memory().percent)
            except Exception:
                pass
        with self._lock:
            return {
                "node_name": platform.node(),
                "endpoint": self.endpoint,
                "cpu": cpu,
                "ram": ram,
                "search_seq": self._search_seq,
                "search_status": self._search_status,
                "search_error": self._search_error,
                "search_results": list(self._search_results),
                "cmd_seq": self._cmd_seq,
                "cmd_status": self._cmd_status,
                "cmd_output": self._cmd_output,
            }

    def open_url_external(self, raw_url: str) -> None:
        url = resolve_navigation_target(raw_url, "duckduckgo")
        if not url:
            return

        def _open() -> None:
            try:
                edge = shutil.which("msedge") or r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
                if os.name == "nt" and os.path.isfile(edge):
                    subprocess.Popen([edge, f"--app={url}"], creationflags=0x00000008)
                else:
                    webbrowser.open(url, new=2)
                with self._lock:
                    self._search_status = "Opened in browser"
                    self._search_seq += 1
            except Exception as exc:
                with self._lock:
                    self._search_error = f"Failed to open URL: {exc}"
                    self._search_status = "Error"
                    self._search_seq += 1

        threading.Thread(target=_open, daemon=True).start()

    def start_search(self, query: str, engine: str = "duckduckgo") -> None:
        q = (query or "").strip()
        if not q:
            return
        if _is_direct_url(q):
            self.open_url_external(q)
            return

        def _worker() -> None:
            try:
                items = _fetch_ddg_results(q)
                if not items:
                    self.open_url_external(resolve_navigation_target(q, engine))
                    return
                with self._lock:
                    self._search_results = items
                    self._search_error = ""
                    self._search_status = f"{len(items)} results"
                    self._search_seq += 1
            except Exception as exc:
                with self._lock:
                    self._search_results = []
                    self._search_error = f"Search error: {exc}"
                    self._search_status = "Error"
                    self._search_seq += 1

        threading.Thread(target=_worker, daemon=True).start()

    def start_command(self, cmd: str) -> None:
        text = (cmd or "").strip()
        if not text:
            return

        def _worker() -> None:
            if self._executor is None or TaskRequest is None:
                out = "HybridExecutor unavailable"
                st = "Unavailable"
            else:
                args: Dict[str, Any] = {"command": text}
                if text.startswith("shell:"):
                    args = {"command": text.split(":", 1)[1].strip()}
                req = TaskRequest(
                    task_id=f"br-{int(time.time() * 1000)}",
                    action="shell.exec",
                    arguments=args,
                    approved=True,
                )
                res = self._executor.execute(req)
                out = (res.stdout or res.stderr or res.result or "(no output)").strip()
                st = f"Done ({res.status})"
            with self._lock:
                self._cmd_output = f"$ {text}\n\n{out[:5000]}"
                self._cmd_status = st
                self._cmd_seq += 1

        threading.Thread(target=_worker, daemon=True).start()


def run_ai_browser(endpoint: str = "Global Relay", state_file: Optional[str] = None) -> int:
    from vps.instance_lock import acquire_single_instance
    acquire_single_instance("ai_browser", replace=True)
    resolved_state = state_file or os.path.join(os.path.expanduser("~"), ".keevgo", "control_state.json")
    try:
        import webview  # type: ignore
    except Exception:
        print("[KeevGO Browser] pywebview unavailable; cannot open GUI.", flush=True)
        return 1

    api = _BrowserAPI(endpoint=endpoint, state_file=resolved_state)
    win = webview.create_window(
        "KeevGO AI Browser",
        html=_BROWSER_UI_HTML,
        js_api=api,
        width=1240,
        height=780,
        background_color="#eef4fb",
    )
    api._main_win = win
    webview.start()
    return 0


def main() -> int:
    endpoint = sys.argv[1] if len(sys.argv) > 1 else "Global Relay"
    state_file = sys.argv[2] if len(sys.argv) > 2 else None
    return run_ai_browser(endpoint=endpoint, state_file=state_file)


if __name__ == "__main__":
    sys.exit(main())
