"""In-app Desktop Auto-Updater for packaged KeevGO Windows builds."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
from typing import Any, Callable, Dict, Optional

APP_VERSION = "2.1.0"
DEFAULT_RELAY_URL = "http://187.55.162.65"


def _parse_ver(v: str) -> tuple[int, ...]:
    parts = []
    for p in str(v or "0").strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts or [0])


def check_desktop_update(relay_http_url: Optional[str] = None) -> Dict[str, Any]:
    base = (relay_http_url or os.getenv("KEEVGO_RELAY_URL") or DEFAULT_RELAY_URL).strip().rstrip("/")
    result: Dict[str, Any] = {
        "available": False,
        "current_version": APP_VERSION,
        "latest_version": APP_VERSION,
        "url": "",
        "sha256": "",
        "notes": "",
        "error": "",
    }
    try:
        req = urllib.request.Request(f"{base}/dl/desktop_version.json", method="GET")
        with urllib.request.urlopen(req, timeout=6) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        latest = str(meta.get("version") or APP_VERSION).strip()
        rel_url = str(meta.get("url") or "/dl/KeevGO-Setup.exe").strip()
        dl_url = rel_url if rel_url.startswith(("http://", "https://")) else f"{base}{rel_url}"
        result.update({
            "latest_version": latest,
            "url": dl_url,
            "sha256": str(meta.get("sha256") or "").strip().lower(),
            "notes": str(meta.get("notes") or "").strip(),
            "available": _parse_ver(latest) > _parse_ver(APP_VERSION),
        })
    except Exception as exc:
        result["error"] = str(exc)
    return result


def download_and_install_update(
    dl_url: str,
    expected_sha256: str = "",
    on_progress: Optional[Callable[[int], None]] = None,
    on_error: Optional[Callable[[str], None]] = None,
    on_quit: Optional[Callable[[], None]] = None,
) -> bool:
    if not dl_url:
        if on_error:
            on_error("Missing installer download URL.")
        return False
    dst = Path(tempfile.gettempdir()) / "KeevGO-Setup-Update.exe"
    try:
        req = urllib.request.Request(dl_url, method="GET")
        h = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=60) as resp, dst.open("wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            read_bytes = 0
            while True:
                buf = resp.read(256 * 1024)
                if not buf:
                    break
                out.write(buf)
                h.update(buf)
                read_bytes += len(buf)
                if on_progress and total > 0:
                    on_progress(min(99, int(read_bytes * 100 / total)))
        if expected_sha256 and h.hexdigest().lower() != expected_sha256.lower():
            dst.unlink(missing_ok=True)
            if on_error:
                on_error("Update checksum mismatch; aborted for safety.")
            return False
        if on_progress:
            on_progress(100)
        flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0
        subprocess.Popen(
            [
                str(dst),
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                "/CLOSEAPPLICATIONS",
                "/RESTARTAPPLICATIONS",
            ],
            creationflags=flags,
            close_fds=True,
        )
        if on_quit:
            on_quit()
        return True
    except Exception as exc:
        if on_error:
            on_error(str(exc))
        return False
