"""Embedded In-App Google OAuth Consent Dialog (keeps sign-in inside KeevGO Desktop)."""

from __future__ import annotations

import json
from typing import Callable, Optional

from PyQt6.QtCore import QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QDialog, QVBoxLayout


class GoogleAuthDialog(QDialog):
    """Modal QWebEngineView dialog that renders Google OAuth inside KeevGO Desktop."""

    def __init__(
        self,
        auth_url: str,
        default_email: str = "",
        on_error: Optional[Callable[[str], None]] = None,
        on_cancelled: Optional[Callable[[], None]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("KeevGO — Sign in with Google")
        self.resize(500, 680)
        self.setModal(True)
        self._default_email = default_email.strip()
        self._on_error = on_error
        self._on_cancelled = on_cancelled
        self._completed = False
        self._autofilled = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._profile = QWebEngineProfile.defaultProfile()
        self._profile.setHttpUserAgent(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        )
        self._page = QWebEnginePage(self._profile, self)
        self._view = QWebEngineView(self)
        self._view.setPage(self._page)
        layout.addWidget(self._view)

        self._view.loadFinished.connect(self._handle_load_finished)
        self._view.setUrl(QUrl(auth_url))

    def mark_completed(self) -> None:
        self._completed = True
        self.accept()

    def _handle_load_finished(self, ok: bool) -> None:
        url = self._view.url().toString()
        if url.startswith("http://127.0.0.1:"):
            return

        if ok and self._default_email and not self._autofilled and "accounts.google.com" in url:
            self._autofilled = True
            email_js = json.dumps(self._default_email)
            self._page.runJavaScript(
                f"""
                (function() {{
                  var el = document.querySelector('input[type="email"], input#identifierId');
                  if (el && !el.value) {{
                    el.focus();
                    el.value = {email_js};
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                  }}
                }})();
                """
            )

        def _inspect_text(text: str):
            raw = (text or "").strip()
            if raw.startswith("{") and ("error_code" in raw or "msg" in raw):
                try:
                    data = json.loads(raw)
                    msg = str(data.get("msg") or data.get("error_description") or data.get("error") or raw)
                except Exception:
                    msg = raw
                self._completed = True
                if self._on_error:
                    self._on_error(msg)
                self.reject()
            elif not ok and not self._completed:
                self._completed = True
                if self._on_error:
                    self._on_error("Unable to load Google sign-in page. Check network and Supabase Auth settings.")
                self.reject()

        self._page.toPlainText(_inspect_text)

    def closeEvent(self, event):
        if not self._completed and self._on_cancelled:
            self._on_cancelled()
        super().closeEvent(event)
