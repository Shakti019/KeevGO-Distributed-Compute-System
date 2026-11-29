from abc import ABC, abstractmethod
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
from queue import Full, Queue
import shutil
import ssl
import subprocess
import threading
from typing import Any, Callable, Dict, Optional


GPU_ACTIONS = frozenset({"llm.infer", "ai.inference", "gpu.exec", "gpu.infer"})
MEDIA_ACTIONS = frozenset({
    "screen.start", "screen.stop", "screen.frame", "screen.mirror",
    "input.start", "input.stop", "input.mouse", "input.key",
})
IO_ACTIONS = frozenset({
    "file.create", "file.write", "file.read", "file.delete", "file.list",
    "dir.create", "git.clone", "http.fetch", "browser.search", "browser.open",
})


@dataclass
class HardwareProfile:
    """Detected CPU and GPU capacity for sizing worker thread pools."""

    cpu_cores: int
    gpu_count: int
    gpu_names: list[str] = field(default_factory=list)

    @classmethod
    def detect(cls) -> "HardwareProfile":
        cpu_cores = os.cpu_count() or 2
        gpu_names: list[str] = []

        try:
            import torch  # type: ignore

            if torch.cuda.is_available():
                count = torch.cuda.device_count()
                for idx in range(count):
                    gpu_names.append(torch.cuda.get_device_name(idx))
        except Exception:
            pass

        if not gpu_names and shutil.which("nvidia-smi"):
            try:
                res = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )
                if res.returncode == 0:
                    gpu_names = [
                        line.strip()
                        for line in res.stdout.splitlines()
                        if line.strip()
                    ]
            except Exception:
                pass

        return cls(
            cpu_cores=cpu_cores,
            gpu_count=len(gpu_names),
            gpu_names=gpu_names,
        )


@dataclass
class TaskRequest:
    """Normalized task payload submitted to the compute pipeline."""

    task_id: str
    action: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    approved: bool = True
    device: str = "auto"

    @classmethod
    def from_dict(cls, data: Dict[str, Any], approved: bool = True) -> "TaskRequest":
        args = data.get("arguments") or {}
        action = str(data.get("action", "unknown"))
        device = str(args.get("device", "auto")).lower()
        return cls(
            task_id=str(data.get("task_id", "unknown")),
            action=action,
            arguments=args,
            approved=approved,
            device=device,
        )


@dataclass
class TaskResult:
    """Structured result emitted by the compute pipeline."""

    task_id: str
    action: str
    status: str
    stdout: str = ""
    stderr: str = ""
    result: str = ""
    executor: str = "cpu"
    sha256: str = ""

    def to_payload(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "action": self.action,
            "status": self.status,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "result": self.result,
            "executor": self.executor,
            "sha256": self.sha256,
        }


class PipelineSecurity:
    """SHA-256 / HMAC-SHA256 integrity and optional TLS context utilities."""

    @staticmethod
    def sha256_hex(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def canonical_json(payload: Dict[str, Any]) -> bytes:
        return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @classmethod
    def sign_payload(cls, secret: str, payload: Dict[str, Any]) -> str:
        return hmac.new(
            secret.encode("utf-8"),
            cls.canonical_json(payload),
            hashlib.sha256,
        ).hexdigest()

    @classmethod
    def verify_payload(cls, secret: str, payload: Dict[str, Any], signature: str) -> bool:
        expected = cls.sign_payload(secret, payload)
        return hmac.compare_digest(expected, signature or "")

    @staticmethod
    def build_tls_context(
        enabled: bool = False,
        ca_file: Optional[str] = None,
        verify_hostname: bool = True,
    ) -> Optional[ssl.SSLContext]:
        if not enabled:
            return None
        ctx = ssl.create_default_context(ssl.Purpose.SERVER_AUTH, cafile=ca_file)
        if not verify_hostname:
            ctx.check_hostname = False
            if not ca_file:
                ctx.verify_mode = ssl.CERT_NONE
        return ctx


class ComputePipelineInterface(ABC):
    """Abstract interface for parallel CPU/GPU compute pipelines."""

    @abstractmethod
    def submit(
        self,
        task: TaskRequest,
        on_complete: Optional[Callable[[TaskResult], None]] = None,
    ) -> Future:
        pass

    @abstractmethod
    def execute_task(self, task: TaskRequest) -> TaskResult:
        pass

    @abstractmethod
    def stats(self) -> Dict[str, Any]:
        pass

    @abstractmethod
    def shutdown(self, wait: bool = True) -> None:
        pass


class BaseComputePipeline(ComputePipelineInterface):
    """
    Base parallel compute pipeline with bounded queueing and separate CPU/GPU
    ThreadPoolExecutors sized to detected hardware.
    """

    def __init__(
        self,
        cpu_workers: Optional[int] = None,
        gpu_workers: Optional[int] = None,
        io_workers: int = 8,
        media_workers: int = 4,
        max_queue_size: int = 128,
    ):
        self.hardware = HardwareProfile.detect()
        self.cpu_workers = cpu_workers or max(2, min(32, self.hardware.cpu_cores * 2))
        self.gpu_workers = gpu_workers or max(1, self.hardware.gpu_count)
        self.io_workers = max(2, io_workers)
        self.media_workers = max(2, media_workers)
        self.task_queue: Queue[TaskRequest] = Queue(maxsize=max(1, max_queue_size))
        self.cpu_pool = ThreadPoolExecutor(
            max_workers=self.cpu_workers,
            thread_name_prefix="shac-cpu",
        )
        self.gpu_pool = ThreadPoolExecutor(
            max_workers=self.gpu_workers,
            thread_name_prefix="shac-gpu",
        )
        self.io_pool = ThreadPoolExecutor(
            max_workers=self.io_workers,
            thread_name_prefix="shac-io",
        )
        self.media_pool = ThreadPoolExecutor(
            max_workers=self.media_workers,
            thread_name_prefix="shac-media",
        )
        self._lock = threading.Lock()
        self._submitted = 0
        self._completed = 0
        self._rejected = 0
        self._closed = False

    def is_gpu_task(self, task: TaskRequest) -> bool:
        if task.device == "gpu":
            return True
        if task.device == "cpu":
            return False
        return task.action in GPU_ACTIONS

    def select_pool(self, task: TaskRequest) -> tuple[str, ThreadPoolExecutor]:
        if task.action in MEDIA_ACTIONS:
            return "media", self.media_pool
        if self.is_gpu_task(task):
            return "gpu", self.gpu_pool
        if task.action in IO_ACTIONS:
            return "io", self.io_pool
        return "cpu", self.cpu_pool

    def submit(
        self,
        task: TaskRequest,
        on_complete: Optional[Callable[[TaskResult], None]] = None,
    ) -> Future:
        if self._closed:
            raise RuntimeError("Compute pipeline is shut down.")
        try:
            self.task_queue.put_nowait(task)
        except Full as exc:
            with self._lock:
                self._rejected += 1
            raise RuntimeError("Compute pipeline task queue is full.") from exc

        exec_kind, pool = self.select_pool(task)
        with self._lock:
            self._submitted += 1

        def _run() -> TaskResult:
            try:
                self.task_queue.get_nowait()
            except Exception:
                pass
            result = self.execute_task(task)
            result.executor = exec_kind
            if not result.sha256:
                result.sha256 = PipelineSecurity.sha256_hex(
                    (result.stdout + result.stderr + result.result).encode("utf-8", errors="replace")
                )
            with self._lock:
                self._completed += 1
            if on_complete is not None:
                on_complete(result)
            return result

        return pool.submit(_run)

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "cpu_cores": self.hardware.cpu_cores,
                "gpu_count": self.hardware.gpu_count,
                "gpu_names": list(self.hardware.gpu_names),
                "cpu_workers": self.cpu_workers,
                "gpu_workers": self.gpu_workers,
                "io_workers": self.io_workers,
                "media_workers": self.media_workers,
                "queued": self.task_queue.qsize(),
                "submitted": self._submitted,
                "completed": self._completed,
                "rejected": self._rejected,
            }

    def shutdown(self, wait: bool = True) -> None:
        self._closed = True
        self.cpu_pool.shutdown(wait=wait)
        self.gpu_pool.shutdown(wait=wait)
        self.io_pool.shutdown(wait=wait)
        self.media_pool.shutdown(wait=wait)
