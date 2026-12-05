"""Google OAuth PKCE Loopback Flow + 7-Day TTL Local Session Store."""

from __future__ import annotations

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import threading
import time
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urlparse
import webbrowser

from database.config import DatabaseConfig, load_database_config
from database.supabase_client import SupabaseGateway


class GoogleAuthManager:
    """Direct Google OAuth sign-in via Supabase with persistent 7-day TTL session."""

    def __init__(
        self,
        config: Optional[DatabaseConfig] = None,
        gateway: Optional[SupabaseGateway] = None,
    ):
        self.config = config or load_database_config()
        self.gateway = gateway or SupabaseGateway(self.config)
        self._lock = threading.Lock()
        self.last_error: str = ""
        self._active_server: Optional[HTTPServer] = None
        self._cancel_ev: Optional[threading.Event] = None

    @staticmethod
    def detect_chrome_profiles() -> List[Dict[str, str]]:
        """Read signed-in Chrome profile emails from Chrome's Local State (no cookies touched)."""
        profiles: List[Dict[str, str]] = []
        local_app = os.environ.get("LOCALAPPDATA", "")
        if not local_app:
            return profiles
        ls_path = Path(local_app) / "Google" / "Chrome" / "User Data" / "Local State"
        if not ls_path.is_file():
            return profiles
        try:
            data = json.loads(ls_path.read_text(encoding="utf-8", errors="ignore"))
            prof_section = data.get("profile") or {}
            last_used = str(prof_section.get("last_used") or "Default")
            info_cache = prof_section.get("info_cache") or {}
            for key, meta in info_cache.items():
                if not isinstance(meta, dict):
                    continue
                email = str(meta.get("user_name") or "").strip()
                if email:
                    profiles.append({
                        "profile_dir": str(key),
                        "name": str(meta.get("name") or key),
                        "email": email,
                        "is_default": "1" if key == last_used else "0",
                    })
            profiles.sort(key=lambda p: (p["is_default"] != "1", p["profile_dir"] != "Default"))
        except Exception:
            pass
        return profiles

    @staticmethod
    def _pkce_pair() -> tuple[str, str]:
        verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        return verifier, challenge

    def load_session(self) -> Optional[Dict[str, Any]]:
        path = self.config.session_file
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return None
            expires_at = float(data.get("expires_at") or 0)
            if time.time() >= expires_at:
                self.clear_session()
                return None
            return data
        except Exception:
            return None

    def save_session(self, session: Dict[str, Any]) -> Dict[str, Any]:
        now = time.time()
        payload = dict(session)
        payload.setdefault("issued_at", now)
        payload["expires_at"] = float(payload["issued_at"]) + self.config.session_ttl_seconds
        self.config.session_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload

    def clear_session(self) -> None:
        try:
            if self.config.session_file.is_file():
                self.config.session_file.unlink()
        except Exception:
            pass

    def ttl_remaining_days(self) -> float:
        sess = self.load_session()
        if not sess:
            return 0.0
        rem = max(0.0, float(sess.get("expires_at", 0)) - time.time())
        return round(rem / 86400.0, 2)

    def cancel_login(self, reason: str = "Google sign-in was cancelled.") -> None:
        self.last_error = reason
        if self._cancel_ev is not None:
            self._cancel_ev.set()
        with self._lock:
            if self._active_server is not None:
                try:
                    self._active_server.server_close()
                except Exception:
                    pass
                self._active_server = None

    def start_google_login(
        self,
        on_complete: Optional[Callable[[bool, Dict[str, Any]], None]] = None,
        timeout_s: int = 180,
        open_url_fn: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Open Google OAuth consent screen (in-app or browser) and await localhost callback."""
        if not self.config.supabase_url:
            self.last_error = "SUPABASE_URL is not configured in .env"
            if on_complete:
                on_complete(False, {"error": self.last_error})
            return

        self.last_error = ""
        with self._lock:
            if self._active_server is not None:
                try:
                    self._active_server.server_close()
                except Exception:
                    pass
                self._active_server = None

        verifier, challenge = self._pkce_pair()
        result_box: Dict[str, Any] = {}
        done_ev = threading.Event()
        self._cancel_ev = done_ev

        class _CallbackHandler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_GET(self):
                parsed = urlparse(self.path)
                if parsed.path == "/favicon.ico":
                    self.send_response(204)
                    self.end_headers()
                    return

                qs = parse_qs(parsed.query)
                if parsed.path == "/token" and "access_token" in qs:
                    result_box["access_token"] = qs["access_token"][0]
                    result_box["refresh_token"] = qs.get("refresh_token", [""])[0]
                    done_ev.set()
                    self._send_html(
                        "<h2>KeevGO Authenticated</h2><p>Returning to KeevGO Desktop...</p>"
                        "<script>setTimeout(function(){ window.close(); }, 300);</script>"
                    )
                    return

                if "code" in qs:
                    result_box["code"] = qs["code"][0]
                    done_ev.set()
                    self._send_html(
                        "<h2>KeevGO Authenticated</h2><p>Returning to KeevGO Desktop...</p>"
                        "<script>setTimeout(function(){ window.close(); }, 300);</script>"
                    )
                    return

                if "error_description" in qs or "error" in qs:
                    result_box["error"] = qs.get("error_description", qs.get("error", ["Auth cancelled"]))[0]
                    done_ev.set()
                    self._send_html(f"<h2>Sign-In Error</h2><p>{result_box['error']}</p>")
                    return

                # Bridge implicit #access_token fragments to /token query params
                self._send_html(
                    "<script>"
                    "const h = new URLSearchParams(window.location.hash.slice(1));"
                    "if (h.get('access_token')) {"
                    "  window.location.replace('/token?access_token=' + encodeURIComponent(h.get('access_token')) + '&refresh_token=' + encodeURIComponent(h.get('refresh_token') || ''));"
                    "} else {"
                    "  document.body.innerHTML = '<h2>Completing KeevGO Sign-In...</h2>';"
                    "}"
                    "</script>"
                )

            def _send_html(self, body: str):
                html = f"<!doctype html><html><body style='font-family:sans-serif;background:#09090b;color:#fff;padding:40px'>{body}</body></html>".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

        server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
        with self._lock:
            self._active_server = server
        port = server.server_address[1]
        redirect_to = f"http://127.0.0.1:{port}/callback"

        def _serve():
            deadline = time.time() + timeout_s
            server.timeout = 0.5
            while not done_ev.is_set() and time.time() < deadline:
                try:
                    server.handle_request()
                except OSError:
                    break
            try:
                server.server_close()
            except Exception:
                pass
            with self._lock:
                if self._active_server is server:
                    self._active_server = None

            if "error" in result_box:
                self.last_error = str(result_box["error"])
                if on_complete:
                    on_complete(False, {"error": self.last_error})
                return

            try:
                access_token = ""
                refresh_token = ""
                user_obj: Dict[str, Any] = {}

                if "code" in result_box:
                    if use_direct_google:
                        res = self.gateway.exchange_direct_google_code(
                            result_box["code"], verifier, redirect_to
                        )
                        tok = res["token"]
                        uinfo = res["userinfo"]
                        access_token = str(tok.get("access_token") or "")
                        refresh_token = str(tok.get("refresh_token") or "")
                        sub = str(uinfo.get("sub") or uinfo.get("email") or "")
                        email = str(uinfo.get("email") or "")
                        full_name = str(uinfo.get("name") or email.split("@")[0] or "KeevGO User")
                        avatar_url = str(uinfo.get("picture") or "")
                        uid = self.gateway.ensure_direct_google_user(sub, email, full_name, avatar_url)
                        user_obj = {
                            "id": uid,
                            "email": email,
                            "user_metadata": {"full_name": full_name, "avatar_url": avatar_url},
                        }
                    else:
                        tok = self.gateway.exchange_oauth_code(result_box["code"], verifier)
                        access_token = str(tok.get("access_token") or "")
                        refresh_token = str(tok.get("refresh_token") or "")
                        user_obj = tok.get("user") or {}
                elif "access_token" in result_box:
                    access_token = str(result_box["access_token"])
                    refresh_token = str(result_box.get("refresh_token") or "")
                    user_obj = self.gateway.fetch_auth_user(access_token)
                else:
                    self.last_error = "Google sign-in timed out. Please try again."
                    if on_complete:
                        on_complete(False, {"error": self.last_error})
                    return

                if not user_obj and access_token:
                    user_obj = self.gateway.fetch_auth_user(access_token)

                uid = str(user_obj.get("id") or "")
                email = str(user_obj.get("email") or "")
                meta = user_obj.get("user_metadata") or {}
                full_name = str(meta.get("full_name") or meta.get("name") or email.split("@")[0] or "KeevGO User")
                avatar_url = str(meta.get("avatar_url") or meta.get("picture") or "")

                if uid:
                    try:
                        self.gateway.ensure_user_records(uid, email, full_name, avatar_url)
                    except Exception:
                        pass

                saved = self.save_session({
                    "user_id": uid,
                    "email": email,
                    "full_name": full_name,
                    "avatar_url": avatar_url,
                    "access_token": access_token,
                    "refresh_token": refresh_token,
                })
                self.last_error = ""
                if on_complete:
                    on_complete(True, saved)
            except Exception as exc:
                self.last_error = str(exc)
                if on_complete:
                    on_complete(False, {"error": self.last_error})

        use_direct_google = self.config.has_direct_google and not (
            self.config.supabase_url and self.config.supabase_anon_key
        )

        threading.Thread(target=_serve, daemon=True).start()

        if use_direct_google:
            auth_params: Dict[str, str] = {
                "client_id": self.config.google_client_id,
                "redirect_uri": redirect_to,
                "response_type": "code",
                "scope": "openid email profile",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "access_type": "offline",
                "prompt": "select_account",
            }
            params = urlencode(auth_params)
            auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{params}"
        else:
            auth_params = {
                "provider": "google",
                "redirect_to": redirect_to,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
            params = urlencode(auth_params)
            auth_url = f"{self.config.supabase_url}/auth/v1/authorize?{params}"

        if open_url_fn is not None:
            open_url_fn(auth_url)
        else:
            self._open_in_secure_app_browser(auth_url)

    @staticmethod
    def _open_in_secure_app_browser(auth_url: str) -> None:
        """Open Google OAuth in Chrome/Edge app-window mode (uses real default browser profile) or fallback."""
        candidates = [
            shutil.which("chrome"),
            shutil.which("chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
            shutil.which("msedge"),
            os.path.join(os.environ.get("PROGRAMFILES(X86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(os.environ.get("PROGRAMFILES", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
        ]
        for exe in candidates:
            if exe and os.path.isfile(exe):
                try:
                    subprocess.Popen(
                        [exe, f"--app={auth_url}", "--window-size=520,680"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return
                except Exception:
                    continue
        webbrowser.open(auth_url, new=2)
