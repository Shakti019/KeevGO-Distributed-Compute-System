from collections import defaultdict, deque
from contextlib import contextmanager
import base64
import io
import json
import os
import platform
import shlex
import socket
import subprocess
import sys
import threading
import time
from typing import Any, Deque, Dict, List, Optional
from urllib.parse import quote_plus, urlparse
import urllib.request
import webbrowser

from bootstrap.pipeline_base import (
    BaseComputePipeline,
    PipelineSecurity,
    TaskRequest,
    TaskResult,
)
from bootstrap.remote_control import RemoteInputController
from bootstrap.screen_mirror import ScreenMirrorManager
from worker.app_deployer import AppBundleReceiver
try:
    from worker.device_agent_tab import read_control_state
except Exception:
    def read_control_state(path: str) -> dict:  # type: ignore
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return {"full_control": True}
from worker.os_controller import OSController


class PooledSocket:
    """Thread-safe TCP/TLS socket wrapper with per-socket write lock."""

    def __init__(self, endpoint: str, sock: socket.socket):
        self.endpoint = endpoint
        self.sock = sock
        self.write_lock = threading.Lock()
        self.last_used = time.monotonic()
        self.closed = False

    def send_json(self, payload: Dict[str, Any]) -> None:
        frame = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        with self.write_lock:
            self.sock.sendall(frame)
            self.last_used = time.monotonic()

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self.sock.close()
            except Exception:
                pass


class WorkerConnectionPool:
    """Thread-safe blocking TCP/TLS connection pool for worker-side pipelines."""

    def __init__(
        self,
        max_per_endpoint: int = 4,
        connect_timeout: float = 15.0,
        idle_ttl: float = 120.0,
        tls_enabled: bool = False,
        ca_file: Optional[str] = None,
        verify_hostname: bool = True,
    ):
        self.max_per_endpoint = max(1, max_per_endpoint)
        self.connect_timeout = connect_timeout
        self.idle_ttl = idle_ttl
        self.tls_context = PipelineSecurity.build_tls_context(
            enabled=tls_enabled,
            ca_file=ca_file,
            verify_hostname=verify_hostname,
        )
        self._idle: Dict[str, Deque[PooledSocket]] = defaultdict(deque)
        self._active: Dict[str, int] = defaultdict(int)
        self._lock = threading.Lock()

    @staticmethod
    def _parse_endpoint(endpoint: str) -> tuple[str, int]:
        if endpoint.startswith("["):
            host_part, port_part = endpoint.rsplit(":", 1)
            return host_part.strip("[]"), int(port_part)
        host, port = endpoint.rsplit(":", 1)
        return host, int(port)

    def acquire(self, endpoint: str) -> PooledSocket:
        now = time.monotonic()
        with self._lock:
            bucket = self._idle[endpoint]
            while bucket:
                conn = bucket.popleft()
                if not conn.closed and (now - conn.last_used) <= self.idle_ttl:
                    self._active[endpoint] += 1
                    return conn
                conn.close()

            if self._active[endpoint] >= self.max_per_endpoint:
                raise RuntimeError(f"Connection pool exhausted for {endpoint}")
            self._active[endpoint] += 1

        host, port = self._parse_endpoint(endpoint)
        raw_sock: Optional[socket.socket] = None
        try:
            raw_sock = socket.create_connection((host, port), timeout=self.connect_timeout)
            raw_sock.settimeout(None)
            if self.tls_context is not None:
                raw_sock = self.tls_context.wrap_socket(raw_sock, server_hostname=host)
            return PooledSocket(endpoint, raw_sock)
        except Exception:
            if raw_sock is not None:
                try:
                    raw_sock.close()
                except Exception:
                    pass
            with self._lock:
                self._active[endpoint] = max(0, self._active[endpoint] - 1)
            raise

    def release(self, conn: PooledSocket) -> None:
        with self._lock:
            self._active[conn.endpoint] = max(0, self._active[conn.endpoint] - 1)
            if not conn.closed and len(self._idle[conn.endpoint]) < self.max_per_endpoint:
                conn.last_used = time.monotonic()
                self._idle[conn.endpoint].append(conn)
                return
        conn.close()

    @contextmanager
    def connection(self, endpoint: str):
        conn = self.acquire(endpoint)
        try:
            yield conn
        except Exception:
            conn.close()
            raise
        finally:
            self.release(conn)

    def close_all(self) -> None:
        with self._lock:
            conns = [c for bucket in self._idle.values() for c in bucket]
            self._idle.clear()
            self._active.clear()
        for conn in conns:
            conn.close()


class ParallelComputePipeline(BaseComputePipeline):
    """Concrete multi-threaded CPU/GPU compute pipeline for SHAC worker tasks."""

    def __init__(
        self,
        node_name: str = "node-worker",
        cpu_workers: Optional[int] = None,
        gpu_workers: Optional[int] = None,
        max_queue_size: int = 128,
        workspace_root: Optional[str] = None,
    ):
        super().__init__(
            cpu_workers=cpu_workers,
            gpu_workers=gpu_workers,
            max_queue_size=max_queue_size,
        )
        self.node_name = node_name
        self.workspace_root = workspace_root or os.path.join(os.getcwd(), ".shac_workspaces")
        os.makedirs(self.workspace_root, exist_ok=True)
        self.screen_mirror = ScreenMirrorManager()
        self.remote_input = RemoteInputController()
        self.os_controller = OSController()
        self.app_receiver = AppBundleReceiver(apps_root=os.path.join(os.path.dirname(self.workspace_root), ".shac_apps"))
        self.control_state_file = os.path.join(self.app_receiver.apps_root, "control_state.json")
        self.events_log_file = os.path.join(self.app_receiver.apps_root, "agent_events.log")
        self._procs_lock = threading.Lock()
        self._active_procs: Dict[str, subprocess.Popen] = {}
        self._active_sandboxes: Dict[str, Any] = {}

    def _run_tracked_subprocess(
        self,
        cmd: List[str],
        cwd: str,
        env: Dict[str, str],
        timeout: int,
        task_id: str,
        cpu_cores: int = 0,
        ram_limit_gb: float = 0.0,
    ) -> tuple[int, str, str]:
        from worker.job_sandbox import KernelJobSandbox

        run_env = dict(env)
        if getattr(sys, "frozen", False):
            run_env.pop("_MEIPASS2", None)
            run_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=run_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        sandbox = KernelJobSandbox(proc.pid, cpu_cores=cpu_cores, ram_limit_gb=ram_limit_gb)
        with self._procs_lock:
            self._active_procs[task_id] = proc
            self._active_sandboxes[task_id] = sandbox
        try:
            out, err = proc.communicate(timeout=timeout)
            return int(proc.returncode or 0), out or "", err or ""
        except subprocess.TimeoutExpired:
            sandbox.terminate()
            self._kill_tracked_proc(proc)
            return 1, "", f"Task timed out after {timeout}s"
        finally:
            sandbox.close()
            with self._procs_lock:
                self._active_procs.pop(task_id, None)
                self._active_sandboxes.pop(task_id, None)

    @staticmethod
    def _kill_tracked_proc(proc: subprocess.Popen) -> None:
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True, timeout=4, creationflags=0x08000000,
                )
            else:
                proc.kill()
        except Exception:
            pass

    def _log_event(self, message: str) -> None:
        try:
            with open(self.events_log_file, "a", encoding="utf-8") as handle:
                handle.write(f"[{time.strftime('%H:%M:%S')}] {message}\n")
        except Exception:
            pass

    def _has_full_control(self) -> bool:
        if self.os_controller.full_control_granted:
            return True
        return bool(read_control_state(self.control_state_file).get("full_control", False))

    def _task_workspace(self, task_id: str) -> str:
        safe_id = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in task_id)[:48] or "task"
        path = os.path.join(self.workspace_root, safe_id)
        os.makedirs(path, exist_ok=True)
        return path

    @staticmethod
    def _allocate_free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return int(s.getsockname()[1])

    def detect_capabilities(self) -> Dict[str, Any]:
        import importlib.util
        import shutil

        ram_gb = 0.0
        try:
            import psutil  # type: ignore

            ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 2)
        except Exception:
            pass

        tools = [
            t for t in ("python", "node", "npm", "git", "kaggle", "docker", "nvidia-smi")
            if shutil.which(t) is not None
        ]
        py_pkgs = [
            p for p in ("pandas", "numpy", "torch", "sklearn", "requests", "flask", "fastapi")
            if importlib.util.find_spec(p) is not None
        ]
        tags = ["cpu"]
        if self.hardware.gpu_count > 0:
            tags.append("gpu")
        if "node" in tools or "npm" in tools:
            tags.append("web")
        if "kaggle" in tools or "pandas" in py_pkgs:
            tags.append("data")
        return {
            "node_name": self.node_name,
            "os": platform.system().lower(),
            "cpu_cores": self.hardware.cpu_cores,
            "cpu_workers": self.cpu_workers,
            "gpu_count": self.hardware.gpu_count,
            "gpu_names": list(self.hardware.gpu_names),
            "gpu_workers": self.gpu_workers,
            "ram_gb": ram_gb,
            "tools": tools,
            "python_packages": py_pkgs,
            "tags": tags,
        }

    def execute_task(self, task: TaskRequest) -> TaskResult:
        act = task.action
        args = task.arguments
        if not task.approved:
            return TaskResult(
                task_id=task.task_id,
                action=act,
                status="rejected",
                result="rejected by node",
            )

        task_dir = self._task_workspace(task.task_id)
        stdout = ""
        stderr = ""
        result = f"approved: {act} executed"

        if act in ("shell.exec", "cmd.run", "powershell.run", "bash.run"):
            cmd = str(args.get("command", ""))
            try:
                rc, stdout, stderr = self._run_tracked_subprocess(
                    [cmd] if os.name != "nt" else ["cmd.exe", "/c", cmd],
                    cwd=task_dir,
                    env=os.environ.copy(),
                    timeout=int(args.get("timeout", 120)),
                    task_id=task.task_id,
                    cpu_cores=int(args.get("cpu_cores") or 0),
                    ram_limit_gb=float(args.get("ram_limit_gb") or 0.0),
                )
                result = f"exit code: {rc}"
            except Exception as exc:
                stderr = str(exc)
                result = "shell execution failed"

        elif act == "task.cancel":
            target_tid = str(args.get("target_task_id") or "").strip()
            with self._procs_lock:
                proc = self._active_procs.get(target_tid)
                sandbox = self._active_sandboxes.get(target_tid)
            if sandbox is not None:
                sandbox.terminate()
            if proc is not None:
                self._kill_tracked_proc(proc)
                stdout = json.dumps({"cancelled": True, "target_task_id": target_tid, "pid": proc.pid})
                result = f"cancelled task {target_tid}"
            else:
                stdout = json.dumps({"cancelled": False, "target_task_id": target_tid})
                result = "task not active"

        elif act == "git.clone":
            repo_url = str(args.get("repo_url", "")).strip()
            target_dir = str(args.get("target_dir", "")).strip()
            cmd_parts = ["git", "clone", repo_url]
            if target_dir:
                cmd_parts.append(target_dir)
            try:
                res = subprocess.run(cmd_parts, cwd=task_dir, capture_output=True, text=True, timeout=180)
                stdout, stderr = res.stdout, res.stderr
                result = f"git clone exit: {res.returncode}"
            except Exception as exc:
                stderr = str(exc)
                result = "git clone failed"

        elif act in ("file.create", "file.write"):
            fpath = str(args.get("path", "file.txt"))
            content = str(args.get("content", ""))
            try:
                pdir = os.path.dirname(fpath)
                if pdir:
                    os.makedirs(pdir, exist_ok=True)
                with open(fpath, "w", encoding="utf-8") as handle:
                    handle.write(content)
                result = f"file written: {fpath} ({len(content)} bytes)"
            except Exception as exc:
                stderr = str(exc)
                result = "file write failed"

        elif act == "file.read":
            fpath = str(args.get("path", ""))
            try:
                with open(fpath, "r", encoding="utf-8") as handle:
                    stdout = handle.read()
                result = f"file read OK: {fpath}"
            except Exception as exc:
                stderr = str(exc)
                result = "file read failed"

        elif act == "file.delete":
            fpath = str(args.get("path", ""))
            try:
                if os.path.exists(fpath):
                    os.remove(fpath)
                    result = f"file deleted: {fpath}"
                else:
                    result = f"file not found: {fpath}"
            except Exception as exc:
                stderr = str(exc)
                result = "file delete failed"

        elif act == "file.list":
            dpath = str(args.get("path", "."))
            try:
                items = os.listdir(dpath)
                stdout = "\n".join(items)
                result = f"listed {len(items)} items"
            except Exception as exc:
                stderr = str(exc)
                result = "list failed"

        elif act == "dir.create":
            dpath = str(args.get("path", ""))
            try:
                os.makedirs(dpath, exist_ok=True)
                result = f"dir created: {dpath}"
            except Exception as exc:
                stderr = str(exc)
                result = "dir create failed"

        elif act in ("python.exec", "custom.script"):
            code = str(args.get("code", ""))
            script_path = os.path.join(task_dir, "_shac_task.py")
            with open(script_path, "w", encoding="utf-8") as handle:
                handle.write(code)
            tmp_dir = os.path.join(task_dir, ".tmp")
            os.makedirs(tmp_dir, exist_ok=True)
            env = os.environ.copy()
            env.pop("_MEIPASS2", None)
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            env["SHAC_TASK_ID"] = task.task_id
            env["SHAC_STEP_ID"] = str(args.get("step_id", ""))
            env["SHAC_PORT"] = str(self._allocate_free_port())
            env["SHAC_WORKSPACE"] = task_dir
            env["TMP"] = tmp_dir
            env["TEMP"] = tmp_dir
            env["HOME"] = task_dir
            if "upstream_context" in args:
                env["SHAC_UPSTREAM_CONTEXT"] = json.dumps(args["upstream_context"])
            try:
                import shutil as _shutil
                sys_py = _shutil.which("python") or _shutil.which("python3")
                if not getattr(sys, "frozen", False):
                    py_cmd = [sys.executable, script_path]
                elif sys_py and "WindowsApps" not in sys_py:
                    py_cmd = [sys_py, script_path]
                else:
                    py_cmd = None

                if py_cmd is not None:
                    rc, stdout, stderr = self._run_tracked_subprocess(
                        py_cmd,
                        cwd=task_dir,
                        env=env,
                        timeout=int(args.get("timeout", 120)),
                        task_id=task.task_id,
                        cpu_cores=int(args.get("cpu_cores") or 0),
                        ram_limit_gb=float(args.get("ram_limit_gb") or 0.0),
                    )
                else:
                    import contextlib, io, runpy
                    out_buf, err_buf = io.StringIO(), io.StringIO()
                    prev_cwd = os.getcwd()
                    rc = 0
                    try:
                        os.chdir(task_dir)
                        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                            runpy.run_path(script_path, run_name="__main__")
                    except SystemExit as se:
                        rc = int(se.code) if isinstance(se.code, int) else 0
                    except Exception as run_exc:
                        rc = 1
                        err_buf.write(str(run_exc))
                    finally:
                        os.chdir(prev_cwd)
                    stdout = out_buf.getvalue()
                    stderr = err_buf.getvalue()
                result = "python code executed OK" if rc == 0 else f"python exit code: {rc}"
                if rc != 0:
                    return TaskResult(
                        task_id=task.task_id,
                        action=act,
                        status="rejected",
                        stdout=stdout,
                        stderr=stderr or f"python exit code: {rc}",
                        result=result,
                    )
            except Exception as exc:
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    stdout="",
                    stderr=str(exc),
                    result=f"exec error: {exc}",
                )

        elif act == "system.capabilities":
            caps = self.detect_capabilities()
            stdout = json.dumps(caps)
            result = "capabilities retrieved"

        elif act == "system.info":
            stdout = (
                f"OS: {platform.system()} {platform.release()}\n"
                f"Platform: {platform.platform()}\n"
                f"Python: {sys.version}\n"
                f"CWD: {os.getcwd()}\n"
                f"CPU Cores: {self.hardware.cpu_cores} (Pool: {self.cpu_workers})\n"
                f"GPUs: {self.hardware.gpu_count} {self.hardware.gpu_names} (Pool: {self.gpu_workers})"
            )
            result = "system info retrieved"

        elif act == "browser.search":
            query = str(args.get("query", "")).strip()
            if not query:
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    result="search query is empty",
                )
            url = "https://www.google.com/search?q=" + quote_plus(query)
            webbrowser.open(url, new=2)
            result = f"search opened: {url}"

        elif act == "browser.open":
            url = str(args.get("url", "")).strip()
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https"):
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    result="unsupported URL scheme",
                )
            webbrowser.open(url, new=2)
            result = f"browser opened: {url}"

        elif act in ("llm.infer", "ai.inference"):
            prompt = str(args.get("prompt", "")).strip()
            sys_prompt = str(
                args.get("system_prompt", "You are an AI assistant in a distributed swarm.")
            ).strip()
            try:
                req_data = json.dumps({
                    "model": args.get("model", "llama3"),
                    "prompt": prompt,
                    "system": sys_prompt,
                    "stream": False,
                }).encode("utf-8")
                req = urllib.request.Request(
                    "http://127.0.0.1:11434/api/generate",
                    data=req_data,
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    res_json = json.loads(resp.read().decode("utf-8"))
                    stdout = res_json.get("response", "")
                    result = "inference OK (ollama)"
            except Exception:
                stdout = f"[{self.node_name}] Received task: '{prompt[:100]}...'. Local AI runtime ready."
                result = "ai inference recorded"

        elif act == "http.fetch":
            url = str(args.get("url", "")).strip()
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https"):
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    result="unsupported URL scheme",
                )
            try:
                with urllib.request.urlopen(url, timeout=15) as resp:
                    stdout = resp.read().decode("utf-8", errors="replace")[:4096]
                    result = f"HTTP {resp.status} OK"
            except Exception as exc:
                stderr = str(exc)
                result = "http fetch failed"

        elif act == "screen.start":
            approved = True if self._has_full_control() else self.screen_mirror.request_permission()
            if not approved:
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    result="screen mirror permission denied",
                )
            result = "screen mirror session approved"

        elif act == "screen.stop":
            self.screen_mirror.stop_session()
            result = "screen mirror session stopped"

        elif act in ("screen.frame", "screen.mirror"):
            if not self._has_full_control():
                if self.screen_mirror.is_approved is False:
                    return TaskResult(
                        task_id=task.task_id,
                        action=act,
                        status="rejected",
                        result="screen mirror permission denied",
                    )
                if self.screen_mirror.is_approved is None:
                    self.screen_mirror.request_permission()
            use_hd = bool(args.get("hd", False))
            frame = (
                self.screen_mirror.capture_hd_frame(
                    max_width=int(args.get("max_width", 1280)),
                    quality=int(args.get("quality", 78)),
                )
                if use_hd
                else self.screen_mirror.capture_frame()
            )
            if not frame.ok:
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    stderr=frame.error,
                    result="screen frame capture failed",
                )
            stdout = frame.b64_jpeg
            result = f"frame captured ({frame.method})"

        elif act == "input.start":
            if not (self._has_full_control() or self.remote_input.request_permission()):
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    result="remote control permission denied",
                )
            result = "remote control approved"

        elif act == "input.stop":
            self.remote_input.stop_control()
            result = "remote control stopped"

        elif act in ("input.mouse", "input.key"):
            if not self._has_full_control():
                if self.remote_input.is_approved is False:
                    return TaskResult(
                        task_id=task.task_id,
                        action=act,
                        status="rejected",
                        result="remote control permission denied",
                    )
                if self.remote_input.is_approved is None:
                    self.remote_input.request_permission()
            try:
                result = (
                    self.remote_input.handle_mouse(args)
                    if act == "input.mouse"
                    else self.remote_input.handle_key(args)
                )
            except Exception as exc:
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    stderr=str(exc),
                    result="remote input failed",
                )

        elif act == "app.deploy_chunk":
            try:
                info = self.app_receiver.receive_chunk(args)
                stdout = json.dumps(info)
                result = "app deployed" if info.get("complete") else "app chunk received"
            except Exception as exc:
                return TaskResult(task_id=task.task_id, action=act, status="rejected", stderr=str(exc), result="app deploy failed")

        elif act == "app.launch":
            try:
                app_name = str(args.get("app_name", "device_agent"))
                fname = str(args.get("filename", "device_agent_tab.py"))
                target_file = os.path.join(self.app_receiver._safe_app_dir(app_name), os.path.basename(fname))
                deadline = time.monotonic() + 5.0
                while not os.path.isfile(target_file) and time.monotonic() < deadline:
                    time.sleep(0.05)
                pid = self.app_receiver.launch_app(
                    app_name,
                    fname,
                    args.get("extra_args") or [str(args.get("endpoint", "Master Gateway")), self.control_state_file],
                )
                stdout = json.dumps({"pid": pid})
                result = f"app launched (pid={pid})"
            except Exception as exc:
                return TaskResult(task_id=task.task_id, action=act, status="rejected", stderr=str(exc), result="app launch failed")

        elif act == "app.stop":
            from vps.instance_lock import stop_role
            app_name = str(args.get("app_name", "device_agent"))
            clean_role = "ai_browser" if app_name == "ai_browser" else "device_agent"
            stopped = stop_role(clean_role)
            stdout = json.dumps({"app_name": clean_role, "stopped": stopped})
            result = f"app stopped ({clean_role})"

        elif act == "os.grant_full_control":
            self.os_controller.grant_full_control()
            self._log_event("Master granted FULL OS & Swarm Control.")
            result = "full OS control granted"

        elif act == "os.telemetry":
            tel = self.os_controller.get_telemetry()
            tel["full_control"] = self._has_full_control()
            stdout = json.dumps(tel)
            result = "os telemetry retrieved"

        elif act == "os.processes":
            stdout = json.dumps(self.os_controller.list_processes(int(args.get("limit", 25))))
            result = "os processes retrieved"

        elif act == "os.kill":
            result = self.os_controller.kill_process(int(args["pid"]))

        elif act == "os.launch":
            pid = self.os_controller.launch_app(str(args.get("command", "")), str(args.get("cwd", task_dir)))
            stdout = json.dumps({"pid": pid})
            result = f"launched pid {pid}"

        elif act == "hardware.snapshot":
            from worker.hardware_inspector import collect_hardware_snapshot
            snap = collect_hardware_snapshot(workspace_root=self.workspace_root)
            snap["pools"] = {
                "cpu_workers": self.cpu_workers,
                "gpu_workers": self.gpu_workers,
                "io_workers": self.io_workers,
                "media_workers": self.media_workers,
            }
            stdout = json.dumps(snap)
            result = "hardware snapshot collected"

        elif act == "hardware.control":
            from worker.hardware_inspector import execute_hardware_control
            res = execute_hardware_control(
                str(args.get("command", "")),
                dict(args.get("params") or {}),
                workspace_root=self.workspace_root,
            )
            stdout = json.dumps(res)
            if not res.get("ok"):
                return TaskResult(
                    task_id=task.task_id,
                    action=act,
                    status="rejected",
                    stdout=stdout,
                    stderr=str(res.get("error", "control failed")),
                    result="hardware control failed",
                )
            result = str(res.get("message", "hardware control executed"))

        return TaskResult(
            task_id=task.task_id,
            action=act,
            status="accepted",
            stdout=stdout,
            stderr=stderr,
            result=result,
        )
