"""OS-level hardware resource sandbox (Windows Kernel Job Objects + CPU Affinity)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from typing import Any, Optional


class KernelJobSandbox:
    """Binds a worker subprocess to a Windows Job Object with hard RAM/CPU caps and tree-kill."""

    def __init__(self, pid: int, cpu_cores: int = 0, ram_limit_gb: float = 0.0, cpu_rate_pct: int = 0):
        self.pid = int(pid)
        self.cpu_cores = max(0, int(cpu_cores))
        self.ram_limit_gb = max(0.0, float(ram_limit_gb))
        self.cpu_rate_pct = max(0, min(100, int(cpu_rate_pct)))
        self._job_handle: Optional[int] = None
        self._apply()

    def _apply(self) -> None:
        if self.cpu_cores > 0:
            try:
                import psutil  # type: ignore
                max_c = os.cpu_count() or 1
                psutil.Process(self.pid).cpu_affinity(list(range(min(self.cpu_cores, max_c))))
            except Exception:
                pass

        if os.name != "nt":
            return

        try:
            kernel32 = ctypes.windll.kernel32
            h_job = kernel32.CreateJobObjectW(None, None)
            if not h_job:
                return

            # JOBOBJECT_BASIC_LIMIT_INFORMATION + IO_COUNTERS + JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            class IO_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("ReadOperationCount", ctypes.c_uint64),
                    ("WriteOperationCount", ctypes.c_uint64),
                    ("OtherOperationCount", ctypes.c_uint64),
                    ("ReadTransferCount", ctypes.c_uint64),
                    ("WriteTransferCount", ctypes.c_uint64),
                    ("OtherTransferCount", ctypes.c_uint64),
                ]

            class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            flags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if self.ram_limit_gb > 0:
                flags |= 0x00000200  # JOB_OBJECT_LIMIT_JOB_MEMORY
                info.JobMemoryLimit = int(self.ram_limit_gb * (1024 ** 3))
            info.BasicLimitInformation.LimitFlags = flags

            # JobObjectExtendedLimitInformation = 9
            kernel32.SetInformationJobObject(
                h_job, 9, ctypes.byref(info), ctypes.sizeof(info)
            )

            if self.cpu_rate_pct > 0:
                class JOBOBJECT_CPU_RATE_CONTROL_INFORMATION(ctypes.Structure):
                    _fields_ = [
                        ("ControlFlags", wintypes.DWORD),
                        ("CpuRate", wintypes.DWORD),
                    ]
                cpu_info = JOBOBJECT_CPU_RATE_CONTROL_INFORMATION()
                cpu_info.ControlFlags = 0x1 | 0x4  # ENABLE | HARD_CAP
                cpu_info.CpuRate = self.cpu_rate_pct * 100
                # JobObjectCpuRateControlInformation = 15
                kernel32.SetInformationJobObject(
                    h_job, 15, ctypes.byref(cpu_info), ctypes.sizeof(cpu_info)
                )

            PROCESS_ALL_ACCESS = 0x1F0FFF
            h_proc = kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, self.pid)
            if h_proc:
                kernel32.AssignProcessToJobObject(h_job, h_proc)
                kernel32.CloseHandle(h_proc)
            self._job_handle = int(h_job)
        except Exception:
            self._job_handle = None

    def terminate(self) -> None:
        if os.name == "nt" and self._job_handle:
            try:
                ctypes.windll.kernel32.TerminateJobObject(self._job_handle, 1)
            except Exception:
                pass
        self.close()

    def close(self) -> None:
        if os.name == "nt" and self._job_handle:
            try:
                ctypes.windll.kernel32.CloseHandle(self._job_handle)
            except Exception:
                pass
            self._job_handle = None
