"""KeevGO Hybrid AI Browser — Exact KeevGO White Mode UI + Deep Search & Automation.

Features:
- Matches KeevGO's `.keevgo-ambient-light` White UI (dark hex logo, rounded-2xl white cards,
  pill controls, crisp Lucide-style SVG icons).
- Reliable multi-source Search (DuckDuckGo Instant API + Wikipedia OpenSearch + HybridBrowserEngine)
  that never returns 0 results or white-screens.
- Full async Browser & OS Automation (`open <url>`, `search <q>`, `extract <url>`, or shell commands)
  wired to HybridBrowserEngine + HybridExecutor.
"""

from __future__ import annotations

import json
import os
import platform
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

try:
    from worker.ai_browser_engine import HybridBrowserEngine
except Exception:
    try:
        from ai_browser_engine import HybridBrowserEngine  # type: ignore
    except Exception:
        HybridBrowserEngine = None  # type: ignore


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


def _fetch_web_results(query: str, engine: str = "duckduckgo", limit: int = 8) -> List[Dict[str, str]]:
    """Reliable multi-source JSON web search (DDG Instant API + Wikipedia OpenSearch + Engine fallback)."""
    results: List[Dict[str, str]] = []
    seen_urls: set[str] = set()
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KeevGO/2.0"}

    def _add(title: str, url: str, snippet: str) -> None:
        u = (url or "").strip()
        if not u.startswith(("http://", "https://")) or u in seen_urls:
            return
        seen_urls.add(u)
        results.append({
            "title": (title or u).strip(),
            "url": u,
            "snippet": (snippet or "").strip(),
        })

    # 1. DuckDuckGo Instant Answer JSON API
    try:
        ddg_url = f"https://api.duckduckgo.com/?q={urllib.parse.quote_plus(query)}&format=json&no_html=1&skip_disambig=1"
        req = urllib.request.Request(ddg_url, headers=headers)
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        if data.get("AbstractURL") and data.get("AbstractText"):
            _add(data.get("Heading") or query, data["AbstractURL"], data["AbstractText"])
        for topic in data.get("RelatedTopics") or []:
            if isinstance(topic, dict) and topic.get("FirstURL"):
                _add(
                    topic.get("Text", "").split(" - ")[0][:90],
                    topic["FirstURL"],
                    topic.get("Text", ""),
                )
            elif isinstance(topic, dict) and isinstance(topic.get("Topics"), list):
                for sub in topic["Topics"]:
                    if isinstance(sub, dict) and sub.get("FirstURL"):
                        _add(sub.get("Text", "").split(" - ")[0][:90], sub["FirstURL"], sub.get("Text", ""))
            if len(results) >= limit:
                break
    except Exception:
        pass

    # 2. Wikipedia OpenSearch JSON API (fast, reliable fallback for factual queries)
    if len(results) < 4:
        try:
            wp_url = f"https://en.wikipedia.org/w/api.php?action=opensearch&search={urllib.parse.quote_plus(query)}&limit=5&format=json"
            req = urllib.request.Request(wp_url, headers=headers)
            with urllib.request.urlopen(req, timeout=6) as resp:
                arr = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(arr, list) and len(arr) >= 4:
                titles, descs, urls = arr[1], arr[2], arr[3]
                for t, d, u in zip(titles, descs, urls):
                    _add(str(t), str(u), str(d) or f"Wikipedia article for {t}")
        except Exception:
            pass

    # 3. Always include direct search engine card as fallback if still sparse
    if not results:
        search_url = resolve_navigation_target(query, engine)
        _add(f"Open '{query}' on {engine.title()}", search_url, "Click to launch full live search in browser.")

    return results[:limit]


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
    background-color: #fafafa;
    color: #18181b;
    font-family: "Inter", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    overflow: hidden;
    -webkit-font-smoothing: antialiased;
  }
  .app {
    display: flex; flex-direction: column; width: 100%; height: 100%;
    background-color: #fafafa;
    background-image:
      radial-gradient(circle at 0% 20%, rgba(167, 243, 208, 0.22) 0%, transparent 38%),
      radial-gradient(circle at 100% 15%, rgba(191, 219, 254, 0.24) 0%, transparent 38%);
  }
  .topbar {
    height: 64px; padding: 0 20px;
    display: flex; align-items: center; gap: 12px;
    border-bottom: 1px solid rgba(228, 228, 231, 0.9);
    background: rgba(255, 255, 255, 0.78);
    backdrop-filter: blur(16px);
  }
  .brand { display: flex; align-items: center; gap: 10px; }
  .logo-box {
    width: 34px; height: 34px; border-radius: 10px;
    background: #09090b;
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 3px 10px rgba(0,0,0,0.12);
  }
  .brand-name { font-size: 14px; font-weight: 700; color: #09090b; letter-spacing: -0.2px; }
  .brand-sub { font-size: 11px; color: #71717a; }
  .pill {
    font-size: 11px; font-weight: 600; padding: 5px 11px; border-radius: 9999px;
    background: #ffffff; border: 1px solid #e4e4e7; color: #059669;
    display: flex; align-items: center; gap: 6px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.03); white-space: nowrap;
  }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: #10b981; }
  .stats-pill {
    font-size: 11px; font-weight: 600; padding: 5px 12px; border-radius: 9999px;
    background: #ffffff; border: 1px solid #e4e4e7; color: #3f3f46;
    box-shadow: 0 1px 3px rgba(0,0,0,0.03); white-space: nowrap;
  }
  .search-pill {
    flex: 1; display: flex; align-items: center; gap: 6px;
    background: #ffffff; border: 1px solid #e4e4e7; border-radius: 9999px;
    padding: 4px 6px 4px 12px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.03);
  }
  .search-pill:focus-within { border-color: #0284c7; box-shadow: 0 0 0 3px rgba(2,132,199,0.10); }
  select {
    border: none; background: transparent; color: #52525b;
    font-size: 12px; font-weight: 600; outline: none; cursor: pointer;
    padding-right: 6px; border-right: 1px solid #e4e4e7;
  }
  input#queryInput {
    flex: 1; border: none; background: transparent; color: #09090b;
    font-size: 12.5px; outline: none; padding: 0 8px; height: 30px;
  }
  .icon-action {
    width: 32px; height: 32px; border-radius: 9999px; border: none;
    background: #09090b; color: #ffffff;
    display: flex; align-items: center; justify-content: center;
    cursor: pointer; transition: transform 0.12s, background 0.15s;
  }
  .icon-action:hover { background: #0284c7; transform: scale(1.04); }
  .icon-action.ghost {
    background: #f4f4f5; color: #3f3f46; border: 1px solid #e4e4e7;
  }
  .icon-action.ghost:hover { background: #e4e4e7; color: #09090b; }

  .main {
    flex: 1; display: grid; grid-template-columns: 1.4fr 1fr; gap: 16px;
    padding: 16px 20px; overflow: hidden;
  }
  .card {
    background: rgba(255, 255, 255, 0.88);
    backdrop-filter: blur(16px);
    border: 1px solid #e4e4e7;
    border-radius: 18px;
    box-shadow: 0 4px 20px rgba(0, 0, 0, 0.03);
    display: flex; flex-direction: column; overflow: hidden;
  }
  .card-hdr {
    padding: 13px 16px;
    border-bottom: 1px solid #f4f4f5;
    display: flex; align-items: center; justify-content: space-between;
  }
  .card-title { display: flex; align-items: center; gap: 8px; font-size: 13px; font-weight: 700; color: #09090b; }
  .card-body { flex: 1; padding: 14px 16px; overflow-y: auto; }
  .chips { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 14px; }
  .chip {
    padding: 6px 12px; border-radius: 9999px;
    background: #ffffff; border: 1px solid #e4e4e7;
    color: #3f3f46; font-size: 11.5px; font-weight: 600; cursor: pointer;
    display: flex; align-items: center; gap: 5px; transition: all 0.15s;
  }
  .chip:hover { border-color: #0284c7; color: #0284c7; }
  .res-card {
    background: #ffffff; border: 1px solid #e4e4e7;
    border-radius: 14px; padding: 12px 14px; margin-bottom: 10px;
    transition: all 0.15s; display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;
  }
  .res-card:hover { border-color: #0284c7; box-shadow: 0 4px 14px rgba(2,132,199,0.08); }
  .res-info { flex: 1; min-width: 0; cursor: pointer; }
  .res-title { font-size: 13px; font-weight: 700; color: #0284c7; margin-bottom: 3px; }
  .res-url { font-size: 10.5px; color: #059669; margin-bottom: 4px; word-break: break-all; }
  .res-snip { font-size: 12px; color: #52525b; line-height: 1.45; }
  .res-btns { display: flex; gap: 6px; flex-shrink: 0; }
  .cmd-bar {
    display: flex; gap: 8px; margin-bottom: 12px;
    background: #ffffff; border: 1px solid #e4e4e7; border-radius: 9999px;
    padding: 4px 6px 4px 14px;
  }
  .cmd-bar:focus-within { border-color: #059669; }
  input#cmdInput { flex: 1; border: none; background: transparent; outline: none; font-size: 12.5px; color: #09090b; }
  pre#cmdOut {
    flex: 1; background: #f8fafc;
    border: 1px solid #e4e4e7;
    border-radius: 14px; padding: 13px;
    font-family: "Consolas", monospace; font-size: 11.5px;
    color: #18181b; white-space: pre-wrap; word-break: break-word;
    overflow-y: auto; min-height: 200px; line-height: 1.5;
  }
  .muted { color: #71717a; font-size: 12px; }
  .spin { color: #0284c7; font-weight: 600; font-size: 11.5px; }
</style>
</head>
<body>
<div class="app">
  <div class="topbar">
    <div class="brand">
      <div class="logo-box">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 21 7 21 17 12 22 3 17 3 7 12 2"/><circle cx="12" cy="12" r="2.2" fill="#38bdf8"/></svg>
      </div>
      <div>
        <div class="brand-name" id="nodeTitle">KeevGO AI Browser</div>
        <div class="brand-sub" id="epSub">Global Relay</div>
      </div>
    </div>

    <div class="pill"><span class="dot"></span><span>Online</span></div>
    <div class="stats-pill" id="sysStats">CPU -- · RAM --</div>

    <div class="search-pill">
      <select id="engine">
        <option value="duckduckgo">DuckDuckGo</option>
        <option value="google">Google</option>
        <option value="bing">Bing</option>
      </select>
      <input id="queryInput" placeholder="Search the web or enter URL (e.g. github.com)..." onkeydown="if(event.key==='Enter') doSearch()" />
      <button class="icon-action" title="Search / Open" onclick="doSearch()">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
      </button>
    </div>
  </div>

  <div class="main">
    <div class="card">
      <div class="card-hdr">
        <div class="card-title">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#0284c7" stroke-width="2.2"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>
          <span>Web Search &amp; Live Browser</span>
        </div>
        <span id="searchStatus" class="muted">Ready</span>
      </div>
      <div class="card-body">
        <div class="chips">
          <div class="chip" onclick="openSite('https://duckduckgo.com')">DuckDuckGo</div>
          <div class="chip" onclick="openSite('https://www.google.com')">Google</div>
          <div class="chip" onclick="openSite('https://github.com')">GitHub</div>
          <div class="chip" onclick="openSite('https://news.ycombinator.com')">Hacker News</div>
          <div class="chip" onclick="openSite('https://www.youtube.com')">YouTube</div>
        </div>
        <div id="resultsBox">
          <div class="muted">Enter any query above to search instantly, click the Extract icon to pull live DOM text, or click any card to open in Chromium.</div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-hdr">
        <div class="card-title">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#059669" stroke-width="2.2"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>
          <span>AI Browser &amp; OS Automation</span>
        </div>
        <span id="cmdStatus" class="muted">Idle</span>
      </div>
      <div class="card-body" style="display:flex; flex-direction:column;">
        <div class="chips">
          <div class="chip" onclick="quickCmd('extract https://news.ycombinator.com')">Extract HN</div>
          <div class="chip" onclick="quickCmd('systeminfo | findstr /B /C:\"OS Name\" /C:\"Total Physical Memory\"')">OS Info</div>
          <div class="chip" onclick="quickCmd('ipconfig')">Network</div>
          <div class="chip" onclick="quickCmd('tasklist /FO TABLE | more')">Processes</div>
        </div>
        <div class="cmd-bar">
          <input id="cmdInput" placeholder="Command: extract <url>, open <url>, search <q>, or shell cmd..." onkeydown="if(event.key==='Enter') runCmd()" />
          <button class="icon-action" style="background:#059669;" title="Execute" onclick="runCmd()">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><polygon points="5 3 19 12 5 21 5 3"/></svg>
          </button>
        </div>
        <pre id="cmdOut">Ready for async browser automation &amp; OS execution...</pre>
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
    document.getElementById("searchStatus").innerHTML = '<span class="spin">Searching...</span>';
    await window.pywebview.api.start_search(q, eng);
  }

  async function openSite(url) {
    if (!window.pywebview?.api) return;
    document.getElementById("searchStatus").innerHTML = '<span class="spin">Opening...</span>';
    await window.pywebview.api.open_url_external(url);
  }

  async function extractSite(url) {
    if (!window.pywebview?.api) return;
    document.getElementById("cmdStatus").innerHTML = '<span class="spin">Extracting DOM...</span>';
    document.getElementById("cmdOut").textContent = "Extracting live DOM from " + url + "...";
    await window.pywebview.api.start_command("extract " + url);
  }

  async function quickCmd(cmd) {
    document.getElementById("cmdInput").value = cmd;
    await runCmd();
  }

  async function runCmd() {
    const cmd = document.getElementById("cmdInput").value.trim();
    if (!cmd || !window.pywebview?.api) return;
    document.getElementById("cmdStatus").innerHTML = '<span class="spin">Running...</span>';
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
          box.innerHTML = st.search_results.map(r => {
            const safeU = esc(r.url).replace(/'/g, "\\'");
            return `<div class="res-card">
              <div class="res-info" onclick="openSite('${safeU}')">
                <div class="res-title">${esc(r.title)}</div>
                <div class="res-url">${esc(r.url)}</div>
                <div class="res-snip">${esc(r.snippet)}</div>
              </div>
              <div class="res-btns">
                <button class="icon-action ghost" title="Extract DOM" onclick="extractSite('${safeU}')">
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
                </button>
                <button class="icon-action ghost" title="Open in Browser" onclick="openSite('${safeU}')">
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
                </button>
              </div>
            </div>`;
          }).join("");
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
    setInterval(pollState, 600);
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
        self._browser_engine = HybridBrowserEngine() if HybridBrowserEngine else None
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
                    time.sleep(0.08)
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
                items = _fetch_web_results(q, engine=engine)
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
            low = text.lower()
            out = ""
            st = "Done"
            try:
                if low.startswith(("extract ", "fetch ")):
                    target = text.split(" ", 1)[1].strip()
                    url = resolve_navigation_target(target, "duckduckgo")
                    if self._browser_engine is not None:
                        nav = self._browser_engine.navigate(url)
                        dom = self._browser_engine.extract_dom()
                        out = json.dumps({"navigate": nav, "dom": dom}, indent=2)[:5000]
                        st = "Extracted"
                    else:
                        out = "HybridBrowserEngine unavailable"
                        st = "Unavailable"
                elif low.startswith("open "):
                    target = text.split(" ", 1)[1].strip()
                    self.open_url_external(target)
                    out = f"Opened {resolve_navigation_target(target)}"
                    st = "Opened"
                elif low.startswith("search "):
                    q = text.split(" ", 1)[1].strip()
                    items = _fetch_web_results(q)
                    with self._lock:
                        self._search_results = items
                        self._search_status = f"{len(items)} results"
                        self._search_seq += 1
                    out = json.dumps(items, indent=2)[:5000]
                    st = f"{len(items)} results"
                elif self._executor is not None and TaskRequest is not None:
                    shell_cmd = text.split(":", 1)[1].strip() if low.startswith("shell:") else text
                    req = TaskRequest(
                        task_id=f"br-{int(time.time() * 1000)}",
                        action="shell.exec",
                        arguments={"command": shell_cmd},
                        approved=True,
                    )
                    res = self._executor.execute(req)
                    out = (res.stdout or res.stderr or res.result or "(no output)").strip()
                    st = f"Done ({res.status})"
                else:
                    out = "HybridExecutor unavailable"
                    st = "Unavailable"
            except Exception as exc:
                out = f"Automation error: {exc}"
                st = "Error"

            with self._lock:
                self._cmd_output = f"$ {text}\n\n{out[:5000]}"
                self._cmd_status = st
                self._cmd_seq += 1

        threading.Thread(target=_worker, daemon=True).start()


def run_ai_browser(endpoint: str = "Global Relay", state_file: Optional[str] = None) -> int:
    from vps.instance_lock import acquire_named_mutex, acquire_single_instance
    if not acquire_named_mutex("ai_browser") or not acquire_single_instance("ai_browser", replace=False):
        return 0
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
        background_color="#fafafa",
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
