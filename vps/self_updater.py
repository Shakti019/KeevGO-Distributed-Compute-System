"""Silent self-updater for frozen keevgo.exe using VPS /dl/version.json."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.parse
import urllib.request
from typing import List, Optional


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def derive_relay_http_url(relay_ws_url: str) -> str:
    parsed = urllib.parse.urlparse(relay_ws_url)
    scheme = "https" if parsed.scheme == "wss" else "http"
    return f"{scheme}://{parsed.netloc}"


def cleanup_old_binary() -> None:
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    try:
        old_path = Path(sys.executable).resolve().with_suffix(".exe.old")
        if old_path.is_file():
            old_path.unlink(missing_ok=True)
    except Exception:
        pass


def check_and_apply_update(
    relay_http_url: str,
    relaunch_args: Optional[List[str]] = None,
    quiet: bool = False,
) -> bool:
    """Check <relay>/dl/version.json and self-update keevgo.exe if SHA256 differs.

    Returns True only if an update was applied and relaunch was triggered (actually exits).
    Returns False if up-to-date, not frozen, or check failed.
    """
    if os.getenv("KEEVGO_NO_AUTO_UPDATE") == "1":
        return False
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return False

    base = relay_http_url.rstrip("/")
    if not base.startswith(("http://", "https://")):
        return False

    exe_path = Path(sys.executable).resolve()
    try:
        local_hash = file_sha256(exe_path).lower()
    except Exception:
        return False

    try:
        req = urllib.request.Request(f"{base}/dl/version.json", method="GET")
        with urllib.request.urlopen(req, timeout=6) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return False

    remote_hash = str(meta.get("sha256") or "").strip().lower()
    if not remote_hash or remote_hash == local_hash:
        return False

    rel_url = str(meta.get("url") or "/dl/keevgo.exe").strip()
    dl_url = rel_url if rel_url.startswith(("http://", "https://")) else f"{base}{rel_url}"
    if not quiet:
        print(f"[AUTO-UPDATE] New keevgo.exe available ({remote_hash[:10]}). Downloading...", flush=True)

    new_path = exe_path.with_name(f"{exe_path.name}.new")
    old_path = exe_path.with_name(f"{exe_path.name}.old")

    try:
        dl_req = urllib.request.Request(dl_url, method="GET")
        with urllib.request.urlopen(dl_req, timeout=45) as resp, new_path.open("wb") as out:
            while True:
                buf = resp.read(256 * 1024)
                if not buf:
                    break
                out.write(buf)
        if file_sha256(new_path).lower() != remote_hash:
            new_path.unlink(missing_ok=True)
            return False
    except Exception:
        try:
            new_path.unlink(missing_ok=True)
        except Exception:
            pass
        return False

    args = relaunch_args if relaunch_args is not None else sys.argv[1:]
    is_daemon = bool(args and args[0] == "daemon")

    try:
        if old_path.is_file():
            try:
                old_path.unlink(missing_ok=True)
            except Exception:
                pass
        os.replace(exe_path, old_path)
        os.replace(new_path, exe_path)
    except Exception:
        # Fallback if AV or file lock prevents renaming the running exe directly
        quoted_args = " ".join(f'"{a}"' if " " in a else a for a in args)
        cmd = (
            f'ping 127.0.0.1 -n 2 >nul & '
            f'move /y "{new_path}" "{exe_path}" >nul & '
            f'"{exe_path}" {quoted_args}'
        )
        flags = 0x08000000 | 0x00000008 if is_daemon else 0
        subprocess.Popen(["cmd.exe", "/c", cmd], creationflags=flags, close_fds=True)
        os._exit(0)

    if not quiet:
        print("[AUTO-UPDATE] Update applied. Restarting keevgo.exe...", flush=True)

    env = dict(os.environ)
    env.pop("_MEIPASS2", None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env["KEEVGO_NO_AUTO_UPDATE"] = "1"
    if is_daemon:
        flags = 0x08000000 | 0x00000200 | 0x00000008
        subprocess.Popen(
            [str(exe_path), *args],
            creationflags=flags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            env=env,
        )
    else:
        rc = subprocess.call([str(exe_path), *args], env=env)
        os._exit(rc)
    os._exit(0)
