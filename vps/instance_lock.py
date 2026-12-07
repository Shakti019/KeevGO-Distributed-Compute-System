"""Single-instance PID lock & zero-console detached process launcher for KeevGO."""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
from typing import Dict, List, Optional


def _pids_dir() -> Path:
    d = Path.home() / ".keevgo" / "pids"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0 or pid == os.getpid():
        return False
    try:
        import psutil  # type: ignore
        return bool(psutil.pid_exists(pid))
    except Exception:
        pass
    if os.name == "nt":
        try:
            res = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True, text=True, timeout=3,
                creationflags=0x08000000,
            )
            return str(pid) in (res.stdout or "")
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def _kill_pid(pid: int) -> None:
    if pid <= 0 or pid == os.getpid():
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/F", "/PID", str(pid)],
                capture_output=True, timeout=4,
                creationflags=0x08000000,
            )
            return
        except Exception:
            pass
    try:
        os.kill(pid, signal.SIGTERM)
    except Exception:
        pass


def acquire_single_instance(role: str, replace: bool = True) -> bool:
    """Ensure only one keevgo process per role ('daemon', 'device_agent', 'ai_browser') runs.

    If replace=True, terminates any previous live instance of `role` before registering self.
    Returns True if this process now owns the lock, False if replace=False and one is already alive.
    """
    pid_file = _pids_dir() / f"{role}.pid"
    if pid_file.is_file():
        try:
            old_pid = int(pid_file.read_text(encoding="utf-8").strip())
        except Exception:
            old_pid = 0
        if _is_pid_alive(old_pid):
            if not replace:
                return False
            _kill_pid(old_pid)
    try:
        pid_file.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass
    return True


_MUTEX_HANDLES: Dict[str, int] = {}


def acquire_named_mutex(role: str) -> bool:
    """Acquire an OS-level named mutex on Windows to prevent duplicate UI windows."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        handle = k32.CreateMutexW(None, False, f"Local\\KeevGO_{role}")
        if not handle:
            return True
        if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return False
        _MUTEX_HANDLES[role] = handle
        return True
    except Exception:
        return True


def is_role_running(role: str) -> bool:
    pid_file = _pids_dir() / f"{role}.pid"
    if not pid_file.is_file():
        return False
    try:
        old_pid = int(pid_file.read_text(encoding="utf-8").strip())
    except Exception:
        return False
    return _is_pid_alive(old_pid)


def write_role_pid(role: str, pid: int) -> None:
    if pid <= 0:
        return
    try:
        (_pids_dir() / f"{role}.pid").write_text(str(pid), encoding="utf-8")
    except Exception:
        pass


def stop_role(role: str) -> bool:
    """Terminate a running role process and clean its PID file."""
    pid_file = _pids_dir() / f"{role}.pid"
    stopped = False
    if pid_file.is_file():
        try:
            old_pid = int(pid_file.read_text(encoding="utf-8").strip())
            if _is_pid_alive(old_pid):
                _kill_pid(old_pid)
                stopped = True
        except Exception:
            pass
        try:
            pid_file.unlink(missing_ok=True)
        except Exception:
            pass
    return stopped


def clean_pyi_env() -> Dict[str, str]:
    env = dict(os.environ)
    env.pop("_MEIPASS2", None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def spawn_detached_no_window(cmd: List[str], cwd: Optional[str] = None) -> int:
    """Spawn a detached process with zero console window and immune to parent CMD close."""
    env = clean_pyi_env()
    if os.name == "nt":
        CREATE_NO_WINDOW = 0x08000000
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        CREATE_BREAKAWAY_FROM_JOB = 0x01000000
        for flags in (
            CREATE_NO_WINDOW | DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB,
            CREATE_NO_WINDOW | DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        ):
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=cwd,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=flags,
                    close_fds=True,
                )
                return int(proc.pid)
            except Exception:
                continue
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    return int(proc.pid)
