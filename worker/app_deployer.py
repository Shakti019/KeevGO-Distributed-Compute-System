import base64
import hashlib
import os
import subprocess
import sys
import threading
import time
import uuid
from typing import Any, Dict, List

_LAUNCH_LOCK = threading.Lock()
_LAST_LAUNCH: Dict[str, float] = {}


class AppDeployer:
    """Master-side packager that splits an application file into <=36 KB SHA-256 chunks."""

    def __init__(self, chunk_size: int = 36_000):
        self.chunk_size = chunk_size

    def build_deploy_chunks(self, app_name: str, entry_filename: str, source_path: str) -> List[Dict[str, Any]]:
        with open(source_path, "rb") as handle:
            raw = handle.read()
        sha256 = hashlib.sha256(raw).hexdigest()
        b64 = base64.b64encode(raw).decode("ascii")
        parts = [b64[i : i + self.chunk_size] for i in range(0, len(b64), self.chunk_size)] or [""]
        transfer_id = uuid.uuid4().hex[:12]
        total = len(parts)
        return [
            {
                "transfer_id": transfer_id,
                "app_name": app_name,
                "filename": entry_filename,
                "idx": idx,
                "total": total,
                "sha256": sha256,
                "data": part,
            }
            for idx, part in enumerate(parts)
        ]


class AppBundleReceiver:
    """Worker-side receiver that reassembles app chunks, verifies SHA-256, and launches apps."""

    def __init__(self, apps_root: str | None = None):
        self.apps_root = apps_root or os.path.join(os.getcwd(), ".shac_apps")
        os.makedirs(self.apps_root, exist_ok=True)
        self._lock = threading.Lock()
        self._buffers: Dict[str, Dict[str, Any]] = {}

    def _safe_app_dir(self, app_name: str) -> str:
        clean = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in app_name) or "app"
        path = os.path.join(self.apps_root, clean)
        os.makedirs(path, exist_ok=True)
        return path

    def receive_chunk(self, args: Dict[str, Any]) -> Dict[str, Any]:
        tid = str(args.get("transfer_id", ""))
        app_name = str(args.get("app_name", "app"))
        filename = os.path.basename(str(args.get("filename", "main.py")))
        idx = int(args.get("idx", -1))
        total = int(args.get("total", 0))
        expected_sha = str(args.get("sha256", ""))
        data = str(args.get("data", ""))

        if not tid or idx < 0 or total <= 0:
            raise ValueError("Invalid app chunk metadata.")

        with self._lock:
            entry = self._buffers.setdefault(tid, {"total": total, "parts": {}, "sha256": expected_sha})
            entry["parts"][idx] = data
            if len(entry["parts"]) < entry["total"]:
                return {"complete": False, "received": len(entry["parts"]), "total": total}
            ordered = [entry["parts"][i] for i in range(total)]
            expected_sha = entry["sha256"] or expected_sha
            del self._buffers[tid]

        raw = base64.b64decode("".join(ordered))
        actual_sha = hashlib.sha256(raw).hexdigest()
        if expected_sha and actual_sha != expected_sha:
            raise ValueError(f"App SHA-256 mismatch: expected {expected_sha}, got {actual_sha}")

        app_dir = self._safe_app_dir(app_name)
        target_path = os.path.join(app_dir, filename)
        with open(target_path, "wb") as handle:
            handle.write(raw)

        return {"complete": True, "path": target_path, "sha256": actual_sha, "bytes": len(raw)}

    def launch_app(self, app_name: str, filename: str, extra_args: List[str] | None = None) -> int:
        app_dir = self._safe_app_dir(app_name)
        target_path = os.path.join(app_dir, os.path.basename(filename))
        args_list = list(extra_args or [])

        if getattr(sys, "frozen", False):
            # Frozen keevgo.exe cannot execute raw .py scripts via sys.executable;
            # dispatch bundled UI apps through `keevgo.exe run-app <app_name>`.
            if app_name in ("device_agent", "ai_browser"):
                cmd = [sys.executable, "run-app", app_name] + args_list
            else:
                import shutil
                py_bin = shutil.which("python") or shutil.which("python3")
                if not py_bin or not os.path.isfile(target_path):
                    raise FileNotFoundError(f"Cannot launch external script '{filename}' in frozen mode.")
                cmd = [py_bin, target_path] + args_list
        else:
            if not os.path.isfile(target_path):
                raise FileNotFoundError(f"Deployed app not found: {target_path}")
            cmd = [sys.executable, target_path] + args_list

        from vps.instance_lock import is_role_running, spawn_detached_no_window, write_role_pid
        if app_name in ("device_agent", "ai_browser"):
            with _LAUNCH_LOCK:
                if is_role_running(app_name):
                    return 0
                now = time.monotonic()
                if (now - _LAST_LAUNCH.get(app_name, 0.0)) < 5.0:
                    return 0
                pid = spawn_detached_no_window(cmd, cwd=app_dir)
                if pid > 0:
                    _LAST_LAUNCH[app_name] = now
                    write_role_pid(app_name, pid)
                return pid
        return spawn_detached_no_window(cmd, cwd=app_dir)
