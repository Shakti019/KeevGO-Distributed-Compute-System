"""
Unified Hybrid Executor combining:
1. 3-Tier Browser Automation (worker/ai_browser_engine.py)
2. Deep OS & Code Execution (worker/os_controller.py + isolated .shac_workspaces/<task_id>/)
3. Remote Desktop Input (bootstrap/remote_control.py)
4. Chunked SHA-256 File Transfer (file.push_chunk / file.pull_chunk)
"""

from abc import ABC, abstractmethod
import base64
from dataclasses import dataclass, field
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import traceback
import uuid
from typing import Any, Dict, List, Optional

try:
    from bootstrap.pipeline_base import TaskRequest, TaskResult
except Exception:
    @dataclass
    class TaskRequest:  # type: ignore
        task_id: str
        action: str
        arguments: Dict[str, Any] = field(default_factory=dict)
        approved: bool = True
        device: str = "auto"

    @dataclass
    class TaskResult:  # type: ignore
        task_id: str
        action: str
        status: str
        stdout: str = ""
        stderr: str = ""
        result: str = ""
        executor: str = "cpu"
        sha256: str = ""

try:
    from bootstrap.remote_control import RemoteInputController
except Exception:
    RemoteInputController = None  # type: ignore

try:
    from worker.ai_browser_engine import HybridBrowserEngine
except Exception:
    from ai_browser_engine import HybridBrowserEngine  # type: ignore

try:
    from worker.device_agent_tab import read_control_state
except Exception:
    try:
        from device_agent_tab import read_control_state  # type: ignore
    except Exception:
        def read_control_state(path: str) -> dict:  # type: ignore
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    return json.load(fh)
            except Exception:
                return {"full_control": True}

try:
    from worker.os_controller import OSController
except Exception:
    from os_controller import OSController  # type: ignore

try:
    from worker.compute_guard import apply_gpu_env, apply_os_limits_to_pid, check_execution_allowed, get_compute_policy
except Exception:
    try:
        from compute_guard import apply_gpu_env, apply_os_limits_to_pid, check_execution_allowed, get_compute_policy  # type: ignore
    except Exception:
        apply_gpu_env = None  # type: ignore
        apply_os_limits_to_pid = None  # type: ignore
        check_execution_allowed = None  # type: ignore
        get_compute_policy = None  # type: ignore


class HybridExecutorInterface(ABC):
    """Interface for unified Browser + OS + File execution."""

    @abstractmethod
    def execute(self, task: TaskRequest) -> TaskResult:
        pass


class HybridExecutor(HybridExecutorInterface):
    """Executes browser, OS, Python, shell, and chunked file tasks in isolated sandboxes."""

    def __init__(
        self,
        workspace_root: Optional[str] = None,
        apps_root: Optional[str] = None,
        prefer_browser_tier: str = "auto",
    ):
        self.workspace_root = workspace_root or os.path.join(os.getcwd(), ".shac_workspaces")
        self.apps_root = apps_root or os.path.join(os.getcwd(), ".shac_apps")
        os.makedirs(self.workspace_root, exist_ok=True)
        os.makedirs(self.apps_root, exist_ok=True)
        self.control_state_file = os.path.join(self.apps_root, "control_state.json")

        self.os_ctrl = OSController()
        self.remote_input = RemoteInputController() if RemoteInputController else None
        self.browser = HybridBrowserEngine(
            profile_dir=os.path.join(self.apps_root, "ai_browser", "profile"),
            prefer_tier=prefer_browser_tier,
        )
        self._file_lock = threading.Lock()
        self._file_buffers: Dict[str, Dict[str, Any]] = {}

    def has_full_control(self) -> bool:
        if self.os_ctrl.full_control_granted:
            return True
        return bool(read_control_state(self.control_state_file).get("full_control", False))

    def _task_dir(self, task_id: str) -> str:
        safe = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in str(task_id))[:48] or "task"
        path = os.path.join(self.workspace_root, safe)
        os.makedirs(path, exist_ok=True)
        return path

    def _safe_workspace_path(self, task_dir: str, rel_path: str) -> str:
        joined = os.path.abspath(os.path.join(task_dir, rel_path))
        root_abs = os.path.abspath(self.workspace_root)
        if not joined.startswith(root_abs):
            raise ValueError(f"Path traversal blocked: {rel_path}")
        return joined

    def execute(self, task: TaskRequest) -> TaskResult:
        act = task.action
        args = task.arguments
        task_dir = self._task_dir(task.task_id)

        try:
            # --- 1. Browser Actions ---
            if act == "browser.navigate":
                res = self.browser.navigate(str(args.get("url", "")))
                return TaskResult(task.task_id, act, "accepted" if res.get("ok") else "rejected", json.dumps(res), res.get("error", ""), "browser.navigate")

            if act == "browser.search":
                res = self.browser.search(str(args.get("query", "")))
                return TaskResult(task.task_id, act, "accepted" if res.get("ok") else "rejected", json.dumps(res), res.get("error", ""), "browser.search")

            if act == "browser.click":
                res = self.browser.click(str(args.get("selector", "")))
                return TaskResult(task.task_id, act, "accepted" if res.get("ok") else "rejected", json.dumps(res), res.get("error", ""), "browser.click")

            if act == "browser.type":
                res = self.browser.type_text(str(args.get("selector", "")), str(args.get("text", "")))
                return TaskResult(task.task_id, act, "accepted" if res.get("ok") else "rejected", json.dumps(res), res.get("error", ""), "browser.type")

            if act == "browser.eval_js":
                res = self.browser.eval_js(str(args.get("script", "")))
                return TaskResult(task.task_id, act, "accepted" if res.get("ok") else "rejected", json.dumps(res), res.get("error", ""), "browser.eval_js")

            if act == "browser.extract":
                res = self.browser.extract_dom()
                return TaskResult(task.task_id, act, "accepted", json.dumps(res), "", "browser.extract")

            if act == "browser.download":
                dl_dir = os.path.join(task_dir, "downloads")
                res = self.browser.download_file(str(args.get("url", "")), dl_dir, str(args.get("filename", "")))
                return TaskResult(task.task_id, act, "accepted" if res.get("ok") else "rejected", json.dumps(res), res.get("error", ""), "browser.download")

            if act == "browser.upload":
                fpath = str(args.get("file_path", ""))
                if not os.path.isabs(fpath):
                    fpath = self._safe_workspace_path(task_dir, fpath)
                res = self.browser.upload_file(
                    str(args.get("url", "")),
                    fpath,
                    str(args.get("field_name", "file")),
                    args.get("extra_fields"),
                )
                return TaskResult(task.task_id, act, "accepted" if res.get("ok") else "rejected", json.dumps(res), res.get("error", ""), "browser.upload")

            # --- 2. Chunked File Transfer Actions ---
            if act == "file.push_chunk":
                tid = str(args.get("transfer_id", ""))
                idx = int(args.get("idx", -1))
                total = int(args.get("total", 0))
                rel_name = os.path.basename(str(args.get("filename", "data.bin")))
                expected_sha = str(args.get("sha256", ""))
                if not tid or idx < 0 or total <= 0:
                    raise ValueError("Invalid file.push_chunk metadata.")

                with self._file_lock:
                    entry = self._file_buffers.setdefault(tid, {"total": total, "parts": {}, "sha256": expected_sha})
                    entry["parts"][idx] = str(args.get("data", ""))
                    if len(entry["parts"]) < total:
                        return TaskResult(task.task_id, act, "accepted", json.dumps({"complete": False, "received": len(entry["parts"]), "total": total}), "", "chunk")
                    ordered = [entry["parts"][i] for i in range(total)]
                    expected_sha = entry["sha256"] or expected_sha
                    del self._file_buffers[tid]

                raw = base64.b64decode("".join(ordered))
                actual_sha = hashlib.sha256(raw).hexdigest()
                if expected_sha and actual_sha != expected_sha:
                    raise ValueError(f"File SHA-256 mismatch: expected {expected_sha}, got {actual_sha}")

                out_path = self._safe_workspace_path(task_dir, rel_name)
                with open(out_path, "wb") as handle:
                    handle.write(raw)
                return TaskResult(task.task_id, act, "accepted", json.dumps({"complete": True, "path": out_path, "sha256": actual_sha, "bytes": len(raw)}), "", "file written")

            if act == "file.pull_chunk":
                src = str(args.get("path", ""))
                if not os.path.isabs(src):
                    src = self._safe_workspace_path(task_dir, src)
                if not os.path.isfile(src):
                    raise FileNotFoundError(f"File not found: {src}")
                chunk_size = int(args.get("chunk_size", 36_000))
                with open(src, "rb") as handle:
                    raw = handle.read()
                sha = hashlib.sha256(raw).hexdigest()
                b64 = base64.b64encode(raw).decode("ascii")
                parts = [b64[i : i + chunk_size] for i in range(0, len(b64), chunk_size)] or [""]
                tid = uuid.uuid4().hex[:12]
                chunks = [
                    {"transfer_id": tid, "filename": os.path.basename(src), "idx": i, "total": len(parts), "sha256": sha, "data": p}
                    for i, p in enumerate(parts)
                ]
                return TaskResult(task.task_id, act, "accepted", json.dumps({"chunks": chunks, "sha256": sha}), "", "file chunked")

            if act == "file.write":
                rel = str(args.get("rel_path") or args.get("path") or "").strip()
                if not rel:
                    raise ValueError("file.write requires rel_path")
                out_path = self._safe_workspace_path(task_dir, rel)
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                content = str(args.get("content", ""))
                raw = content.encode("utf-8")
                with open(out_path, "wb") as handle:
                    handle.write(raw)
                sha = hashlib.sha256(raw).hexdigest()
                return TaskResult(
                    task.task_id,
                    act,
                    "accepted",
                    json.dumps({"path": out_path, "rel_path": rel, "bytes": len(raw), "sha256": sha}),
                    "",
                    "file written",
                    sha256=sha,
                )

            if act == "file.read":
                rel = str(args.get("rel_path") or args.get("path") or "").strip()
                if not rel:
                    raise ValueError("file.read requires rel_path")
                src_path = self._safe_workspace_path(task_dir, rel)
                if not os.path.isfile(src_path):
                    raise FileNotFoundError(f"File not found: {rel}")
                max_bytes = int(args.get("max_bytes", 262_144))
                with open(src_path, "r", encoding="utf-8", errors="replace") as handle:
                    text = handle.read(max_bytes)
                return TaskResult(task.task_id, act, "accepted", text, "", f"read:{len(text)}")

            if act == "file.list":
                entries = []
                for root_p, _dirs, files in os.walk(task_dir):
                    for fn in files:
                        full = os.path.join(root_p, fn)
                        rel_p = os.path.relpath(full, task_dir).replace("\\", "/")
                        entries.append({"rel_path": rel_p, "bytes": os.path.getsize(full)})
                return TaskResult(task.task_id, act, "accepted", json.dumps({"workspace": task_dir, "files": entries}), "", f"files:{len(entries)}")

            # --- 3. Deep OS & Code Execution Actions ---
            if act == "os.telemetry":
                tel = self.os_ctrl.get_telemetry()
                tel["full_control"] = self.has_full_control()
                return TaskResult(task.task_id, act, "accepted", json.dumps(tel), "", "os telemetry")

            if act == "os.processes":
                return TaskResult(task.task_id, act, "accepted", json.dumps(self.os_ctrl.list_processes(int(args.get("limit", 25)))), "", "os processes")

            if act == "os.windows":
                return TaskResult(task.task_id, act, "accepted", json.dumps(self.os_ctrl.list_windows(int(args.get("limit", 25)))), "", "os windows")

            if act == "os.launch":
                pid = self.os_ctrl.launch_app(str(args.get("command", "")), str(args.get("cwd", task_dir)))
                return TaskResult(task.task_id, act, "accepted", json.dumps({"pid": pid}), "", "os launched")

            if act == "hardware.snapshot":
                from worker.hardware_inspector import collect_hardware_snapshot
                snap = collect_hardware_snapshot(workspace_root=self.workspace_root)
                return TaskResult(task.task_id, act, "accepted", json.dumps(snap), "", "hardware snapshot")

            if act == "hardware.control":
                from worker.hardware_inspector import execute_hardware_control
                res = execute_hardware_control(
                    str(args.get("command", "")),
                    dict(args.get("params") or {}),
                    workspace_root=self.workspace_root,
                )
                return TaskResult(
                    task.task_id,
                    act,
                    "accepted" if res.get("ok") else "rejected",
                    json.dumps(res),
                    str(res.get("error", "")),
                    str(res.get("message", "hardware control")),
                )

            if act == "python.exec":
                step_id = str(args.get("step_id", ""))
                if step_id not in ("hw_snap", "hw_ctrl") and check_execution_allowed is not None:
                    allowed, reason = check_execution_allowed(self.apps_root)
                    if not allowed:
                        return TaskResult(task.task_id, act, "rejected", "", reason, "compute guard blocked")
                t0 = time.time()
                rel_script = str(args.get("file_path", "")).strip()
                if rel_script:
                    spath = self._safe_workspace_path(task_dir, rel_script)
                    if "code" in args and args["code"]:
                        os.makedirs(os.path.dirname(spath), exist_ok=True)
                        with open(spath, "w", encoding="utf-8") as handle:
                            handle.write(str(args["code"]))
                else:
                    spath = os.path.join(task_dir, "_hybrid_task.py")
                    with open(spath, "w", encoding="utf-8") as handle:
                        handle.write(str(args.get("code", "")))
                tmp_dir = os.path.join(task_dir, ".tmp")
                os.makedirs(tmp_dir, exist_ok=True)
                env = os.environ.copy()
                env.update({
                    "SHAC_TASK_ID": task.task_id,
                    "SHAC_WORKSPACE": task_dir,
                    "TMP": tmp_dir,
                    "TEMP": tmp_dir,
                    "HOME": task_dir,
                })
                if "upstream_context" in args:
                    env["SHAC_UPSTREAM_CONTEXT"] = json.dumps(args["upstream_context"])
                policy = get_compute_policy(self.apps_root) if get_compute_policy else {}
                if step_id not in ("hw_snap", "hw_ctrl") and apply_gpu_env and policy:
                    apply_gpu_env(env, policy)
                proc = subprocess.Popen(
                    [sys.executable, spath],
                    cwd=task_dir,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                if step_id not in ("hw_snap", "hw_ctrl") and apply_os_limits_to_pid and policy:
                    apply_os_limits_to_pid(proc.pid, policy)
                stdout_s, stderr_s = proc.communicate(timeout=int(args.get("timeout", 120)))
                dur_ms = int((time.time() - t0) * 1000)
                return TaskResult(task.task_id, act, "accepted" if proc.returncode == 0 else "rejected", stdout_s or "", stderr_s or "", f"exit:{proc.returncode} ({dur_ms}ms)")

            if act == "shell.exec":
                if check_execution_allowed is not None:
                    allowed, reason = check_execution_allowed(self.apps_root)
                    if not allowed:
                        return TaskResult(task.task_id, act, "rejected", "", reason, "compute guard blocked")
                t0 = time.time()
                proc = subprocess.Popen(
                    str(args.get("command", "")),
                    shell=True,
                    cwd=task_dir,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                if apply_os_limits_to_pid and get_compute_policy:
                    apply_os_limits_to_pid(proc.pid, get_compute_policy(self.apps_root))
                stdout_s, stderr_s = proc.communicate(timeout=int(args.get("timeout", 120)))
                dur_ms = int((time.time() - t0) * 1000)
                return TaskResult(task.task_id, act, "accepted" if proc.returncode == 0 else "rejected", stdout_s or "", stderr_s or "", f"exit:{proc.returncode} ({dur_ms}ms)")

            return TaskResult(task.task_id, act, "rejected", "", f"Unknown action: {act}", "unsupported")
        except Exception as exc:
            tb = traceback.format_exc(limit=8)
            return TaskResult(task.task_id, act, "rejected", "", f"{exc}\n{tb}", f"{act} failed")

    def close(self) -> None:
        self.browser.close()
