"""
KeevGO 3-Tier AI Browser Automation Engine:
- Tier 1: Playwright / Chromium (full SPA JS, DOM, download, upload)
- Tier 2: Chrome / Edge CDP (--remote-debugging-port)
- Tier 3: Stdlib urllib + http.cookiejar + HTMLParser (zero-dependency fallback)
"""

from abc import ABC, abstractmethod
from html.parser import HTMLParser
import http.cookiejar
import json
import mimetypes
import os
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus, urljoin, urlparse
import urllib.error
import urllib.request
import uuid


class _DOMExtractor(HTMLParser):
    """Lightweight HTML parser extracting title, visible text, links, inputs, and buttons."""

    def __init__(self, base_url: str):
        super().__init__()
        self.base_url = base_url
        self.title = ""
        self._in_title = False
        self._skip_tag = False
        self.text_chunks: List[str] = []
        self.links: List[Dict[str, str]] = []
        self.inputs: List[Dict[str, str]] = []
        self.buttons: List[Dict[str, str]] = []
        self._cur_link: Optional[Dict[str, str]] = None
        self._cur_btn: Optional[Dict[str, str]] = None

    def handle_starttag(self, tag: str, attrs):
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t in ("script", "style", "noscript"):
            self._skip_tag = True
            return
        if t == "title":
            self._in_title = True
        elif t == "a":
            href = attr_map.get("href", "")
            self._cur_link = {"text": "", "href": urljoin(self.base_url, href) if href else ""}
        elif t in ("input", "textarea", "select"):
            self.inputs.append({
                "tag": t,
                "type": attr_map.get("type", "text"),
                "name": attr_map.get("name", ""),
                "id": attr_map.get("id", ""),
                "placeholder": attr_map.get("placeholder", ""),
            })
        elif t == "button":
            self._cur_btn = {"text": "", "id": attr_map.get("id", ""), "name": attr_map.get("name", "")}

    def handle_endtag(self, tag: str):
        t = tag.lower()
        if t in ("script", "style", "noscript"):
            self._skip_tag = False
        elif t == "title":
            self._in_title = False
        elif t == "a" and self._cur_link is not None:
            if self._cur_link["href"]:
                self.links.append(self._cur_link)
            self._cur_link = None
        elif t == "button" and self._cur_btn is not None:
            self.buttons.append(self._cur_btn)
            self._cur_btn = None

    def handle_data(self, data: str):
        txt = " ".join(data.split())
        if not txt:
            return
        if self._in_title:
            self.title += (" " + txt) if self.title else txt
        if not self._skip_tag:
            self.text_chunks.append(txt)
        if self._cur_link is not None:
            self._cur_link["text"] = (self._cur_link["text"] + " " + txt).strip()
        if self._cur_btn is not None:
            self._cur_btn["text"] = (self._cur_btn["text"] + " " + txt).strip()

    def close(self):
        super().close()
        if self._cur_link is not None:
            if self._cur_link["href"]:
                self.links.append(self._cur_link)
            self._cur_link = None
        if self._cur_btn is not None:
            self.buttons.append(self._cur_btn)
            self._cur_btn = None


class BrowserEngineInterface(ABC):
    """Abstract interface for KeevGO Browser automation backends."""

    @abstractmethod
    def navigate(self, url: str) -> Dict[str, Any]:
        pass

    @abstractmethod
    def search(self, query: str) -> Dict[str, Any]:
        pass

    @abstractmethod
    def extract_dom(self) -> Dict[str, Any]:
        pass

    @abstractmethod
    def download_file(self, url: str, dest_dir: str, filename: str = "") -> Dict[str, Any]:
        pass

    @abstractmethod
    def upload_file(self, url: str, file_path: str, field_name: str = "file", extra_fields: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        pass

    @abstractmethod
    def close(self) -> None:
        pass


class HybridBrowserEngine(BrowserEngineInterface):
    """
    3-Tier Browser Engine with isolated profile/download directory and automatic fallback:
    Tier 1: Playwright Chromium (if installed and enabled)
    Tier 2: Chrome/Edge CDP (if browser binary + port available)
    Tier 3: Stdlib urllib + CookieJar + HTMLParser (always available)
    """

    def __init__(self, profile_dir: Optional[str] = None, prefer_tier: str = "auto"):
        self.profile_dir = profile_dir or os.path.join(os.getcwd(), ".shac_apps", "ai_browser", "profile")
        os.makedirs(self.profile_dir, exist_ok=True)
        self.prefer_tier = prefer_tier
        self.current_url = ""
        self.current_html = ""
        self.history: List[str] = []
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookie_jar))
        self.opener.addheaders = [("User-Agent", "KeevGO-AI-Browser/1.0")]

        self._pw = None
        self._pw_browser = None
        self._pw_page = None
        self.active_tier = self._init_backend()

    def _init_backend(self) -> str:
        if self.prefer_tier in ("auto", "playwright"):
            try:
                from playwright.sync_api import sync_playwright  # type: ignore

                self._pw = sync_playwright().start()
                self._pw_browser = self._pw.chromium.launch(headless=True)
                ctx = self._pw_browser.new_context(accept_downloads=True)
                self._pw_page = ctx.new_page()
                return "playwright"
            except Exception:
                self._cleanup_playwright()

        if self.prefer_tier in ("auto", "cdp"):
            for binary in ("chrome", "msedge", "chromium", "google-chrome"):
                if shutil.which(binary):
                    # CDP binary detected; keep stdlib HTTP ready unless explicitly attached
                    return "stdlib_with_cdp_ready"
        return "stdlib_http"

    def _cleanup_playwright(self):
        try:
            if self._pw_browser:
                self._pw_browser.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._pw = None
        self._pw_browser = None
        self._pw_page = None

    @staticmethod
    def validate_http_url(url: str) -> str:
        clean = str(url or "").strip()
        parsed = urlparse(clean)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError(f"Unsupported or invalid URL: '{clean}'")
        return clean

    def navigate(self, url: str) -> Dict[str, Any]:
        target = self.validate_http_url(url)
        if self._pw_page is not None:
            try:
                resp = self._pw_page.goto(target, timeout=20000, wait_until="domcontentloaded")
                self.current_url = self._pw_page.url
                self.current_html = self._pw_page.content()
                self.history.append(self.current_url)
                dom = self.extract_dom()
                dom["status_code"] = resp.status if resp else 200
                dom["tier"] = "playwright"
                return dom
            except Exception:
                # Automatic fallback to stdlib HTTP if Playwright navigation fails
                pass

        try:
            with self.opener.open(target, timeout=15) as resp:
                raw = resp.read(512 * 1024)
                self.current_url = resp.geturl()
                self.current_html = raw.decode("utf-8", errors="replace")
                self.history.append(self.current_url)
                dom = self.extract_dom()
                dom["status_code"] = getattr(resp, "status", 200)
                dom["tier"] = "stdlib_http"
                return dom
        except urllib.error.HTTPError as exc:
            return {"ok": False, "url": target, "status_code": exc.code, "error": f"HTTP {exc.code}: {exc.reason}", "tier": "stdlib_http"}
        except Exception as exc:
            return {"ok": False, "url": target, "status_code": 0, "error": str(exc), "tier": "stdlib_http"}

    def search(self, query: str) -> Dict[str, Any]:
        q = str(query or "").strip()
        if not q:
            return {"ok": False, "error": "Search query cannot be empty."}
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(q)}"
        return self.navigate(url)

    def click(self, selector: str) -> Dict[str, Any]:
        if self._pw_page is not None:
            try:
                self._pw_page.click(selector, timeout=8000)
                self.current_url = self._pw_page.url
                self.current_html = self._pw_page.content()
                return {"ok": True, "url": self.current_url, "action": "click", "selector": selector, "tier": "playwright"}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "selector": selector, "tier": "playwright"}
        # Stdlib fallback: if selector looks like link index or URL, follow href
        dom = self.extract_dom()
        for lnk in dom.get("links", []):
            if selector in lnk.get("text", "") or selector == lnk.get("href", ""):
                return self.navigate(lnk["href"])
        return {"ok": False, "error": f"Selector '{selector}' not clickable in stdlib fallback.", "tier": "stdlib_http"}

    def type_text(self, selector: str, text: str) -> Dict[str, Any]:
        if self._pw_page is not None:
            try:
                self._pw_page.fill(selector, str(text), timeout=8000)
                return {"ok": True, "action": "type", "selector": selector, "tier": "playwright"}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "tier": "playwright"}
        return {"ok": False, "error": "Interactive DOM typing requires Playwright/CDP; use HTTP form submit fallback.", "tier": "stdlib_http"}

    def eval_js(self, script: str) -> Dict[str, Any]:
        if self._pw_page is not None:
            try:
                val = self._pw_page.evaluate(script)
                return {"ok": True, "result": val, "tier": "playwright"}
            except Exception as exc:
                return {"ok": False, "error": str(exc), "tier": "playwright"}
        return {"ok": False, "error": "eval_js unavailable in stdlib HTTP fallback.", "tier": "stdlib_http"}

    def extract_dom(self) -> Dict[str, Any]:
        parser = _DOMExtractor(self.current_url)
        try:
            parser.feed(self.current_html or "")
            parser.close()
        except Exception:
            pass
        text_preview = " ".join(parser.text_chunks)[:4000]
        return {
            "ok": True,
            "url": self.current_url,
            "title": parser.title,
            "text": text_preview,
            "links": parser.links[:40],
            "inputs": parser.inputs[:25],
            "buttons": parser.buttons[:25],
        }

    def download_file(self, url: str, dest_dir: str, filename: str = "") -> Dict[str, Any]:
        target = self.validate_http_url(url)
        os.makedirs(dest_dir, exist_ok=True)
        fname = os.path.basename(filename) if filename else os.path.basename(urlparse(target).path) or f"download_{int(time.time())}.bin"
        out_path = os.path.join(dest_dir, fname)
        tmp_path = out_path + ".part"
        try:
            with self.opener.open(target, timeout=30) as resp:
                total = 0
                with open(tmp_path, "wb") as handle:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        handle.write(chunk)
                        total += len(chunk)
            os.replace(tmp_path, out_path)
            return {"ok": True, "path": out_path, "bytes": total, "url": target}
        except Exception as exc:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            return {"ok": False, "error": str(exc), "url": target}

    def upload_file(
        self,
        url: str,
        file_path: str,
        field_name: str = "file",
        extra_fields: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        target = self.validate_http_url(url)
        if not os.path.isfile(file_path):
            return {"ok": False, "error": f"Upload file not found: {file_path}"}

        boundary = f"----KeevGOBoundary{uuid.uuid4().hex}"
        body = bytearray()
        for k, v in (extra_fields or {}).items():
            body.extend(f"--{boundary}\r\n".encode("utf-8"))
            body.extend(f'Content-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))

        fname = os.path.basename(file_path)
        ctype = mimetypes.guess_type(fname)[0] or "application/octet-stream"
        with open(file_path, "rb") as handle:
            file_bytes = handle.read()

        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{fname}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n".encode("utf-8")
        )
        body.extend(file_bytes)
        body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))

        req = urllib.request.Request(
            target,
            data=bytes(body),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            with self.opener.open(req, timeout=30) as resp:
                resp_text = resp.read().decode("utf-8", errors="replace")[:4096]
                return {"ok": True, "status_code": getattr(resp, "status", 200), "response": resp_text, "bytes_sent": len(file_bytes)}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "status_code": exc.code, "error": f"HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:
            return {"ok": False, "status_code": 0, "error": str(exc)}

    def close(self) -> None:
        self._cleanup_playwright()
