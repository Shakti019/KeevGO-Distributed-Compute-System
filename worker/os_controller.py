from abc import ABC, abstractmethod
import csv
import ctypes
import io
import os
import platform
import shutil
import subprocess
import threading
from typing import Any, Dict, List


class OSControlInterface(ABC):
    """Interface for deep OS-level device control and telemetry."""

    @abstractmethod
    def get_telemetry(self) -> Dict[str, Any]:
        pass

    @abstractmethod
    def list_processes(self, limit: int = 25) -> List[Dict[str, Any]]:
        pass

    @abstractmethod
    def kill_process(self, pid: int) -> str:
        pass

    @abstractmethod
    def launch_app(self, command: str, cwd: str = "") -> int:
        pass


class OSController(OSControlInterface):
    """
    Deep OS controller with multi-tier stdlib/native fallbacks:
    - Tier 1: psutil (cross-platform)
    - Tier 2: Windows ctypes (GlobalMemoryStatusEx, EnumWindows, SetForegroundWindow) & tasklist
    - Tier 3: Linux /proc/meminfo & ps fallback
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._full_control_granted = False

    @property
    def full_control_granted(self) -> bool:
        with self._lock:
            return self._full_control_granted

    def grant_full_control(self) -> None:
        with self._lock:
            self._full_control_granted = True

    def revoke_full_control(self) -> None:
        with self._lock:
            self._full_control_granted = False

    @staticmethod
    def _fallback_memory_stats() -> tuple[float, float, float]:
        """Return (ram_percent, ram_used_gb, ram_total_gb) without psutil."""
        if os.name == "nt":
            try:
                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                stat = MEMORYSTATUSEX()
                stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                    total_gb = round(stat.ullTotalPhys / (1024 ** 3), 2)
                    used_gb = round((stat.ullTotalPhys - stat.ullAvailPhys) / (1024 ** 3), 2)
                    return float(stat.dwMemoryLoad), used_gb, total_gb
            except Exception:
                pass
        elif os.path.isfile("/proc/meminfo"):
            try:
                info: Dict[str, int] = {}
                with open("/proc/meminfo", "r", encoding="utf-8") as handle:
                    for line in handle:
                        parts = line.split(":")
                        if len(parts) == 2:
                            val = parts[1].strip().split()[0]
                            info[parts[0].strip()] = int(val)
                total_kb = info.get("MemTotal", 0)
                avail_kb = info.get("MemAvailable", info.get("MemFree", 0))
                if total_kb > 0:
                    used_kb = max(0, total_kb - avail_kb)
                    pct = round((used_kb / float(total_kb)) * 100.0, 1)
                    return pct, round(used_kb / (1024 ** 2), 2), round(total_kb / (1024 ** 2), 2)
            except Exception:
                pass
        return 0.0, 0.0, 0.0

    @staticmethod
    def _fallback_cpu_percent() -> float:
        if hasattr(os, "getloadavg"):
            try:
                load1 = os.getloadavg()[0]
                cores = os.cpu_count() or 1
                return round(min(100.0, (load1 / float(cores)) * 100.0), 1)
            except Exception:
                pass
        return 0.0

    def get_telemetry(self, use_psutil: bool = True) -> Dict[str, Any]:
        cpu_pct = 0.0
        ram_pct = 0.0
        ram_used_gb = 0.0
        ram_total_gb = 0.0
        used_psutil = False

        if use_psutil:
            try:
                import psutil  # type: ignore

                cpu_pct = float(psutil.cpu_percent(interval=0.05))
                vm = psutil.virtual_memory()
                ram_pct = float(vm.percent)
                ram_used_gb = round(vm.used / (1024 ** 3), 2)
                ram_total_gb = round(vm.total / (1024 ** 3), 2)
                used_psutil = True
            except Exception:
                used_psutil = False

        if not used_psutil:
            cpu_pct = self._fallback_cpu_percent()
            ram_pct, ram_used_gb, ram_total_gb = self._fallback_memory_stats()

        disk_free_gb = 0.0
        disk_total_gb = 0.0
        try:
            usage = shutil.disk_usage(os.getcwd())
            disk_free_gb = round(usage.free / (1024 ** 3), 2)
            disk_total_gb = round(usage.total / (1024 ** 3), 2)
        except Exception:
            pass

        return {
            "hostname": platform.node(),
            "os": platform.system(),
            "release": platform.release(),
            "cpu_cores": os.cpu_count() or 2,
            "cpu_percent": cpu_pct,
            "ram_percent": ram_pct,
            "ram_used_gb": ram_used_gb,
            "ram_total_gb": ram_total_gb,
            "disk_free_gb": disk_free_gb,
            "disk_total_gb": disk_total_gb,
            "full_control": self.full_control_granted,
        }

    def list_processes(self, limit: int = 25, use_psutil: bool = True) -> List[Dict[str, Any]]:
        procs: List[Dict[str, Any]] = []
        if use_psutil:
            try:
                import psutil  # type: ignore

                for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
                    info = p.info
                    mem_mb = round((info["memory_info"].rss / (1024 ** 2)), 1) if info.get("memory_info") else 0.0
                    procs.append({
                        "pid": info["pid"],
                        "name": info.get("name") or "",
                        "cpu": info.get("cpu_percent") or 0.0,
                        "mem_mb": mem_mb,
                    })
                procs.sort(key=lambda x: x["mem_mb"], reverse=True)
                return procs[:limit]
            except Exception:
                procs = []

        # Fallback: Windows CreateToolhelp32Snapshot (instant, <5ms) -> tasklist -> Unix ps
        if os.name == "nt":
            try:
                class PROCESSENTRY32W(ctypes.Structure):
                    _fields_ = [
                        ("dwSize", ctypes.c_ulong),
                        ("cntUsage", ctypes.c_ulong),
                        ("th32ProcessID", ctypes.c_ulong),
                        ("th32DefaultHeapID", ctypes.c_void_p),
                        ("th32ModuleID", ctypes.c_ulong),
                        ("cntThreads", ctypes.c_ulong),
                        ("th32ParentProcessID", ctypes.c_ulong),
                        ("pcPriClassBase", ctypes.c_long),
                        ("dwFlags", ctypes.c_ulong),
                        ("szExeFile", ctypes.c_wchar * 260),
                    ]

                k32 = ctypes.windll.kernel32
                k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
                k32.CloseHandle.argtypes = [ctypes.c_void_p]
                snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
                if snap and snap != ctypes.c_void_p(-1).value:
                    try:
                        pe = PROCESSENTRY32W()
                        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
                        if k32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(pe)):
                            while True:
                                procs.append({
                                    "pid": int(pe.th32ProcessID),
                                    "name": pe.szExeFile,
                                    "cpu": 0.0,
                                    "mem_mb": 0.0,
                                })
                                if len(procs) >= limit or not k32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(pe)):
                                    break
                        if procs:
                            return procs[:limit]
                    finally:
                        k32.CloseHandle(ctypes.c_void_p(snap))
            except Exception:
                pass
            try:
                res = subprocess.run(
                    ["tasklist", "/FO", "CSV", "/NH"],
                    capture_output=True,
                    text=True,
                    timeout=12,
                )
                for row in csv.reader(io.StringIO(res.stdout)):
                    if len(row) >= 5:
                        mem_digits = "".join(c for c in row[4] if c.isdigit())
                        mem_mb = round(int(mem_digits) / 1024.0, 1) if mem_digits else 0.0
                        procs.append({
                            "pid": int(row[1]) if row[1].isdigit() else 0,
                            "name": row[0],
                            "cpu": 0.0,
                            "mem_mb": mem_mb,
                        })
                procs.sort(key=lambda x: x["mem_mb"], reverse=True)
                return procs[:limit]
            except Exception:
                return []
        else:
            try:
                res = subprocess.run(
                    ["ps", "-eo", "pid,comm,%cpu,rss", "--no-headers"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                for line in res.stdout.splitlines():
                    parts = line.split()
                    if len(parts) >= 4:
                        procs.append({
                            "pid": int(parts[0]),
                            "name": parts[1],
                            "cpu": float(parts[2]),
                            "mem_mb": round(int(parts[3]) / 1024.0, 1),
                        })
                procs.sort(key=lambda x: x["mem_mb"], reverse=True)
                return procs[:limit]
            except Exception:
                return []

    def list_windows(self, limit: int = 30) -> List[Dict[str, Any]]:
        """List visible top-level windows (Windows native ctypes)."""
        windows: List[Dict[str, Any]] = []
        if os.name != "nt":
            return windows
        try:
            user32 = ctypes.windll.user32
            user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
            user32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
            user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
            EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

            def _cb(hwnd, _lparam):
                if user32.IsWindowVisible(hwnd):
                    length = user32.GetWindowTextLengthW(hwnd)
                    if length > 0:
                        buf = ctypes.create_unicode_buffer(length + 1)
                        user32.GetWindowTextW(hwnd, buf, length + 1)
                        title = buf.value.strip()
                        if title:
                            windows.append({"hwnd": int(hwnd), "title": title})
                return len(windows) < limit

            user32.EnumWindows(EnumWindowsProc(_cb), 0)
        except Exception:
            pass
        return windows[:limit]

    def focus_window(self, title_substr: str) -> bool:
        if os.name != "nt" or not title_substr:
            return False
        needle = title_substr.lower()
        for win in self.list_windows(limit=100):
            if needle in win["title"].lower():
                try:
                    user32 = ctypes.windll.user32
                    user32.ShowWindow(win["hwnd"], 9)  # SW_RESTORE
                    user32.SetForegroundWindow(win["hwnd"])
                    return True
                except Exception:
                    return False
        return False

    def kill_process(self, pid: int) -> str:
        try:
            import psutil  # type: ignore

            proc = psutil.Process(int(pid))
            proc.terminate()
            return f"terminated pid {pid}"
        except Exception:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/PID", str(int(pid))], capture_output=True, timeout=5)
                return f"taskkill pid {pid}"
            os.kill(int(pid), 15)
            return f"sigterm pid {pid}"

    def launch_app(self, command: str, cwd: str = "") -> int:
        kwargs: Dict[str, Any] = {"cwd": cwd or os.getcwd()}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        proc = subprocess.Popen(command, shell=True, **kwargs)
        return int(proc.pid)

    @staticmethod
    def get_clipboard() -> str:
        try:
            import tkinter as tk

            root = tk.Tk()
            root.withdraw()
            try:
                return str(root.clipboard_get())
            finally:
                root.destroy()
        except Exception:
            if os.name == "nt":
                res = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard"], capture_output=True, text=True, timeout=3)
                return res.stdout.strip()
            return ""

    @staticmethod
    def set_clipboard(text: str) -> bool:
        try:
            import tkinter as tk

            root = tk.Tk()
            root.withdraw()
            try:
                root.clipboard_clear()
                root.clipboard_append(text)
                root.update()
                return True
            finally:
                root.destroy()
        except Exception:
            if os.name == "nt":
                subprocess.run(["clip"], input=text, text=True, timeout=3)
                return True
            return False
