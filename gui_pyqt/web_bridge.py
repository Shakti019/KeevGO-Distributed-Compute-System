import json
import os
import threading
import time
from typing import Any, Callable, Dict, Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot

from database.user_control import UserControlManager
from models.agent_loop import SwarmAgentLoop
from models.catalog import ModelCatalog
from models.downloader import ModelDownloadWorker
from skills.skills_manager import SkillsManager
from vps.master_relay_client import MasterRelayClient
from compute_grid.grid_manager import ComputeGridManager


class WebBridgeAdapter(QObject):
    """Exposes SwarmBridge, SwarmAgentLoop, ModelCatalog, ModelDownloadWorker, and SkillsManager via QWebChannel."""

    state_json_changed = pyqtSignal(str)
    log_json_emitted = pyqtSignal(str)
    task_json_received = pyqtSignal(str)
    agent_event_json = pyqtSignal(str)
    model_download_json = pyqtSignal(str)
    hardware_snapshot_json = pyqtSignal(str)
    hardware_control_json = pyqtSignal(str)
    grid_state_json = pyqtSignal(str)
    scanner_state_json = pyqtSignal(str)
    auth_state_json = pyqtSignal(str)
    update_state_json = pyqtSignal(str)
    open_auth_dialog = pyqtSignal(str)
    auth_completed = pyqtSignal()
    _relay_state_dirty = pyqtSignal()
    _relay_task_received = pyqtSignal(object)

    def __init__(
        self,
        bridge,
        on_open_terminal: Optional[Callable[[str, str], None]] = None,
        on_open_screen: Optional[Callable[[str, str], None]] = None,
        on_theme_changed: Optional[Callable[[str], None]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.bridge = bridge
        self._on_open_terminal = on_open_terminal
        self._on_open_screen = on_open_screen
        self._on_theme_changed = on_theme_changed
        self._last_state: Dict[str, Any] = {
            "server_running": False,
            "host": "0.0.0.0",
            "port": 8765,
            "channel_id": "Ready",
            "active_nodes": [],
            "pending_nodes": [],
            "admin_authenticated": bool(getattr(bridge, "admin_authenticated", False)),
            "theme": "light",
        }
        self._catalog = ModelCatalog()
        self._skills = SkillsManager()
        self._active_loop: Optional[SwarmAgentLoop] = None
        self._download_worker: Optional[ModelDownloadWorker] = None
        self._last_state_json: str = ""
        self._hw_snap_tasks: set[str] = set()
        self._hw_ctrl_tasks: set[str] = set()
        self._hw_deployed_nodes: set[str] = set()
        self._prev_online_ids: set[str] = set()
        self.user_controls = UserControlManager()
        self._last_auth_json: str = ""
        self._sync_inflight: bool = False

        self._controls_timer = QTimer(self)
        self._controls_timer.setInterval(10000)
        self._controls_timer.timeout.connect(self._poll_user_controls_async)
        self._controls_timer.start()

        self._raw_bridge_state: Dict[str, Any] = dict(self._last_state)
        self._state_emit_timer = QTimer(self)
        self._state_emit_timer.setSingleShot(True)
        self._state_emit_timer.setInterval(250)
        self._state_emit_timer.timeout.connect(self._emit_merged_state)
        self._relay_state_dirty.connect(self._schedule_emit_merged_state)
        self._relay_task_received.connect(lambda resp: self.bridge.task_response_received.emit(resp))
        self.global_relay = MasterRelayClient(
            on_nodes_changed=lambda: self._relay_state_dirty.emit(),
            on_task_response=lambda resp: self._relay_task_received.emit(resp),
            on_log=lambda lvl, msg: self._handle_log_emitted(lvl, msg),
            on_scanner_state=lambda st: self.scanner_state_json.emit(json.dumps(st)),
        )
        self.bridge._global_relay = self.global_relay
        self.compute_grid = ComputeGridManager(
            dispatch_fn=lambda nid, act, args: self._dispatch_task_any(nid, act, args),
            on_state_changed=lambda snap: self.grid_state_json.emit(json.dumps(snap)),
        )
        self._maybe_start_global_relay()

        self.bridge.state_updated.connect(self._handle_state_updated)
        self.bridge.log_emitted.connect(self._handle_log_emitted)
        self.bridge.task_response_received.connect(self._handle_task_received)
        self._update_meta: Dict[str, Any] = {"available": False, "installing": False, "progress": 0, "current_version": "2.1.0", "latest_version": "2.1.0"}
        QTimer.singleShot(3500, self.check_desktop_update)

    def _maybe_start_global_relay(self):
        sess = self.user_controls.auth.load_session()
        if sess and sess.get("email"):
            self.global_relay.start(str(sess["email"]))

    def _schedule_emit_merged_state(self):
        if not self._state_emit_timer.isActive():
            self._state_emit_timer.start()

    def _emit_merged_state(self):
        merged = dict(self._raw_bridge_state)
        merged["theme"] = self._last_state.get("theme", "light")
        lan_active = list(merged.get("active_nodes") or [])
        lan_pending = list(merged.get("pending_nodes") or [])
        g_active = self.global_relay.get_active_nodes()
        g_pending = self.global_relay.get_pending_nodes()
        seen_ids = {x.get("id") for x in lan_active}
        merged["active_nodes"] = lan_active + [n for n in g_active if n["id"] not in seen_ids]
        merged["pending_nodes"] = lan_pending + g_pending
        self._last_state = merged
        self.compute_grid.sync_active_nodes(merged.get("active_nodes") or [])
        online_ids = {
            str(n.get("id"))
            for n in merged.get("active_nodes", [])
            if isinstance(n, dict) and n.get("id")
        }
        dropped = self._prev_online_ids - online_ids
        for nid in dropped:
            self._hw_deployed_nodes.discard(nid)
            self.bridge._deployed_tab_nodes.discard(nid.strip().lower())
        self._prev_online_ids = online_ids

        # Only auto-deploy Floating Device Tab if Admin explicitly enabled auto_deploy_tab;
        # otherwise keep worker screen clean until Admin pushes Tab/Web manually.
        if len(g_active) <= 10:
            for gn in g_active:
                gnid = str(gn.get("id") or "")
                gname = str(gn.get("name") or gnid)
                deploy_key = (gname or gnid).strip().lower()
                if getattr(self.bridge, "auto_deploy_tab", False) and gnid and deploy_key not in self.bridge._deployed_tab_nodes:
                    self.bridge._deployed_tab_nodes.add(deploy_key)
                    threading.Thread(target=self.bridge.deploy_device_tab, args=(gnid,), daemon=True).start()
                if gnid and gnid not in self._hw_deployed_nodes:
                    self._hw_deployed_nodes.add(gnid)
                    tid = self.global_relay.send_task(gnid, "hardware.snapshot", {"step_id": "hw_snap"})
                    if tid:
                        self._hw_snap_tasks.add(tid)
        encoded = json.dumps(merged)
        if encoded == self._last_state_json:
            return
        self._last_state_json = encoded
        self.state_json_changed.emit(encoded)

    def _handle_state_updated(self, state: Dict[str, Any]):
        self._raw_bridge_state = dict(state)
        self._schedule_emit_merged_state()

    def _handle_log_emitted(self, level: str, message: str):
        payload = {
            "id": f"{time.time():.6f}",
            "ts": time.strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        }
        self.log_json_emitted.emit(json.dumps(payload))

    def _handle_task_received(self, resp: Dict[str, Any]):
        self.compute_grid.handle_task_response(resp)
        tid = str(resp.get("task_id") or "")
        step_id = str(resp.get("step_id") or "")
        action = str(resp.get("action") or "")
        if tid in self._hw_snap_tasks or step_id == "hw_snap" or action == "hardware.snapshot":
            self._hw_snap_tasks.discard(tid)
            raw_out = str(resp.get("stdout") or "").strip()
            data: Dict[str, Any] = {}
            for line in reversed(raw_out.splitlines()):
                s = line.strip()
                if s.startswith("{") and s.endswith("}"):
                    try:
                        parsed = json.loads(s)
                        if isinstance(parsed, dict):
                            data = parsed
                            break
                    except Exception:
                        continue
            nid = str(resp.get("node_id") or "")
            if isinstance(data, dict) and data.get("cpu"):
                data["node_id"] = nid
                self.compute_grid.update_from_hardware_snapshot(nid, data)
                self.hardware_snapshot_json.emit(json.dumps(data))
            else:
                err = str(resp.get("stderr") or raw_out or "Worker returned empty hardware telemetry")
                if "No module named" in err or "ImportError" in err:
                    self._hw_deployed_nodes.discard(nid)
                self.hardware_snapshot_json.emit(json.dumps({
                    "node_id": nid,
                    "error": err[:500],
                }))
            return
        if tid in self._hw_ctrl_tasks or step_id == "hw_ctrl" or action == "hardware.control":
            self._hw_ctrl_tasks.discard(tid)
            raw_out = str(resp.get("stdout") or "").strip()
            data = {}
            for line in reversed(raw_out.splitlines()):
                s = line.strip()
                if s.startswith("{") and s.endswith("}"):
                    try:
                        parsed = json.loads(s)
                        if isinstance(parsed, dict):
                            data = parsed
                            break
                    except Exception:
                        continue
            nid = str(resp.get("node_id") or "")
            if not data:
                data = {"ok": False, "error": resp.get("stderr") or "Control failed"}
            if "No module named" in str(data.get("error") or ""):
                self._hw_deployed_nodes.discard(nid)
            data["node_id"] = nid
            self.hardware_control_json.emit(json.dumps(data))
            return
        if self._active_loop is not None:
            self._active_loop.on_task_response(resp)
        self.task_json_received.emit(json.dumps(resp))

    def _emit_auth_state(self, force: bool = False):
        encoded = json.dumps(self.user_controls.get_auth_state(), sort_keys=True)
        if not force and encoded == self._last_auth_json:
            return
        self._last_auth_json = encoded
        self.auth_state_json.emit(encoded)

    def _poll_user_controls_async(self):
        if self._sync_inflight or not self.user_controls.auth.load_session():
            return
        self._sync_inflight = True

        def _worker():
            try:
                self.user_controls.sync(force=True)
                self._emit_auth_state(force=False)
            except Exception:
                pass
            finally:
                self._sync_inflight = False

        threading.Thread(target=_worker, daemon=True).start()

    def _require_feature(self, feature_key: str) -> bool:
        active_cnt = len(self._last_state.get("active_nodes", []))
        allowed, reason = self.user_controls.check_permission(feature_key, active_devices=active_cnt)
        if not allowed:
            self._handle_log_emitted("ERROR", reason)
            self._emit_auth_state(force=True)
            return False
        return True

    @pyqtSlot(result=str)
    def get_auth_state(self) -> str:
        encoded = json.dumps(self.user_controls.get_auth_state(), sort_keys=True)
        self._last_auth_json = encoded
        return encoded

    @pyqtSlot()
    def start_google_login(self):
        def _done(ok: bool, info: Dict[str, Any]):
            if ok:
                self.user_controls.sync(force=True)
                self._maybe_start_global_relay()
                self._handle_log_emitted("SUCCESS", f"Signed in as {info.get('email', 'Google User')} (7-day TTL)")
            else:
                self._handle_log_emitted("ERROR", str(info.get("error") or "Google sign-in failed"))
            self.auth_completed.emit()
            self._emit_auth_state(force=True)

        self.user_controls.auth.start_google_login(on_complete=_done)

    def report_auth_error(self, message: str):
        self.user_controls.auth.cancel_login(reason=message)
        self._handle_log_emitted("ERROR", message)
        self._emit_auth_state(force=True)

    def cancel_google_login(self):
        self.user_controls.auth.cancel_login("Google sign-in window was closed.")
        self._emit_auth_state(force=True)

    @pyqtSlot()
    def sign_out(self):
        self.global_relay.stop()
        self.user_controls.auth.clear_session()
        self.user_controls.auth.last_error = ""
        self._emit_auth_state(force=True)
        self._handle_log_emitted("INFO", "Signed out of KeevGO session.")

    @pyqtSlot()
    def sync_user_controls(self):
        self.user_controls.sync(force=True)
        self._emit_auth_state(force=True)

    @pyqtSlot(result=str)
    def get_initial_state(self) -> str:
        return json.dumps(self._last_state)

    @pyqtSlot(str, int, str)
    def start_server(self, host: str, port: int, mode: str):
        if not self._require_feature("allow_gateway"):
            return
        self.bridge.start_server(host, port, mode)

    @pyqtSlot()
    def stop_server(self):
        self.bridge.stop_server()

    @pyqtSlot(str, result=str)
    def create_channel(self, endpoint: str) -> str:
        if not self._require_feature("allow_add_device"):
            return ""
        return self.bridge.create_channel(endpoint) or ""

    @pyqtSlot(str, result=str)
    def create_global_join_code(self, relay_url: str) -> str:
        if not self._require_feature("allow_add_device"):
            return ""
        import secrets
        base = (relay_url or os.getenv("KEEVGO_RELAY_URL") or "http://187.55.162.65").strip().rstrip("/")
        channel_id = str(self._last_state.get("channel_id") or "SWARM-GLOBAL")
        if channel_id == "Ready":
            channel_id = f"SWARM-{secrets.token_hex(4).upper()}"
        code = f"KV-{secrets.token_hex(2).upper()}"
        secret = secrets.token_hex(16)
        sess = self.user_controls.auth.load_session() or {}
        owner_uid = str(sess.get("user_id") or "") or None
        email = str(sess.get("email") or "kshaktisingh111@gmail.com")
        username = email.split("@")[0].lower() if "@" in email else email
        try:
            self.user_controls.gateway.create_join_token(
                code=code,
                owner_user_id=owner_uid,
                channel_id=channel_id,
                relay_url=base,
                channel_secret=secret,
            )
        except Exception:
            pass
        return json.dumps({
            "code": code,
            "username": username,
            "channel_id": channel_id,
            "relay_url": base,
            "connect_cmd": f"keevgo connect --username {username}",
            "linux_cmd": f"curl -sL {base}/connect/{username} | python3 -",
            "windows_cmd": f'powershell -NoProfile -ExecutionPolicy Bypass -Command "(New-Object Net.WebClient).DownloadString(\'{base}/ps-connect/{username}\') | iex"',
            "cli_cmd": f"keevgo join {code} --relay {base}",
        })

    @pyqtSlot(str, result=bool)
    def copy_to_clipboard(self, text: str) -> bool:
        try:
            from PyQt6.QtWidgets import QApplication
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(str(text or ""))
                return True
        except Exception:
            pass
        return False

    @pyqtSlot(str)
    def approve_node(self, request_id: str):
        if not self._require_feature("approve_node"):
            return
        if self.global_relay.has_request(request_id) or self.global_relay.has_node(request_id) or str(request_id).startswith("vps-"):
            self.global_relay.approve_node(request_id)
            return
        self.bridge.approve_node(request_id)

    @pyqtSlot(str)
    def reject_node(self, request_id: str):
        if self.global_relay.has_request(request_id):
            self.global_relay.reject_node(request_id)
            return
        self.bridge.reject_node(request_id)

    @pyqtSlot(str)
    def disconnect_node(self, node_id: str):
        self._hw_deployed_nodes.discard(node_id)
        self.bridge._deployed_tab_nodes.discard(node_id.strip().lower())
        if self.global_relay.has_node(node_id):
            self.global_relay.disconnect_node(node_id)
            return
        self.bridge.disconnect_node(node_id)

    def _dispatch_task_any(self, target: str, action: str, args: Dict[str, Any]) -> str:
        if self.global_relay.has_node(target):
            return self.global_relay.send_task(target, action, args)
        return self.bridge.send_task(target, action, args) or ""

    @pyqtSlot(str, str, str, result=str)
    def send_task(self, target: str, action: str, args_json: str) -> str:
        try:
            args = json.loads(args_json) if args_json else {}
        except Exception:
            args = {}
        return self._dispatch_task_any(target, action, args)

    @pyqtSlot(result=str)
    def get_grid_state(self) -> str:
        return json.dumps(self.compute_grid.get_snapshot())

    @pyqtSlot(str, str, int, float, bool)
    def update_grid_allocation(self, node_id: str, pool: str, cores: int, ram_gb: float, gpu_enabled: bool):
        self.compute_grid.set_node_allocation(
            node_id,
            pool=pool if pool in ("active", "standby") else None,
            allocated_cores=cores if cores > 0 else None,
            allocated_ram_gb=ram_gb if ram_gb > 0 else None,
            gpu_enabled=gpu_enabled,
        )

    @pyqtSlot(str, str, int, bool, result=str)
    def submit_grid_job(self, job_type: str, payload: str, requested_cores: int, use_gpu: bool) -> str:
        return json.dumps(self.compute_grid.submit_job(job_type, payload, requested_cores, use_gpu))

    @pyqtSlot(str, str, int, bool, str, result=str)
    def submit_grid_job_with_options(
        self, job_type: str, payload: str, requested_cores: int, use_gpu: bool, options_json: str
    ) -> str:
        try:
            opts = json.loads(options_json) if options_json else {}
        except Exception:
            opts = {}
        return json.dumps(self.compute_grid.submit_job(job_type, payload, requested_cores, use_gpu, options=opts))

    @pyqtSlot(str, str, result=bool)
    def retry_grid_shard(self, job_id: str, shard_id: str) -> bool:
        return self.compute_grid.retry_shard(job_id, shard_id)

    @pyqtSlot()
    def refresh_grid_telemetry(self):
        for gn in self.global_relay.get_active_nodes():
            gnid = str(gn.get("id") or "")
            if gnid:
                tid = self.global_relay.send_task(gnid, "hardware.snapshot", {"step_id": "hw_snap"})
                if tid:
                    self._hw_snap_tasks.add(tid)

    @pyqtSlot(str)
    def stop_grid_job(self, job_id: str):
        self.compute_grid.stop_job(job_id)

    @pyqtSlot()
    def clean_grid_jobs(self):
        self.compute_grid.clean_all()

    @pyqtSlot(bool)
    def set_auto_deploy_tab(self, enabled: bool):
        self.bridge.auto_deploy_tab = bool(enabled)
        self._handle_log_emitted("INFO", f"Auto-launch Floating Tab set to {'ON' if enabled else 'OFF'}")

    @pyqtSlot(str)
    def deploy_device_tab(self, target: str):
        try:
            self.bridge.deploy_device_tab(target)
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"deploy_device_tab failed: {exc}")

    @pyqtSlot(str)
    def close_device_tab(self, target: str):
        try:
            self.bridge.stop_app(target, "device_agent")
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"close_device_tab failed: {exc}")

    @pyqtSlot(str)
    def deploy_ai_browser(self, target: str):
        if not self._require_feature("allow_ai_browser"):
            return
        try:
            self.bridge.deploy_ai_browser(target)
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"deploy_ai_browser failed: {exc}")

    @pyqtSlot(str)
    def close_ai_browser(self, target: str):
        try:
            self.bridge.stop_app(target, "ai_browser")
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"close_ai_browser failed: {exc}")

    @pyqtSlot()
    def trigger_scanner_scan(self):
        self.global_relay.request_scanner_scan()

    @pyqtSlot(str, str)
    def wake_scanner_device(self, node_id: str, mac_addr: str = ""):
        self.global_relay.send_scanner_wake(node_id, mac_addr)

    @pyqtSlot(str, bool)
    def set_keep_awake(self, node_id: str, enabled: bool):
        self._dispatch_task_any(node_id, "scanner.keep_awake", {"enabled": bool(enabled)})

    @pyqtSlot(str, str)
    def open_terminal(self, node_id: str, addr: str):
        if not self._require_feature("allow_terminal"):
            return
        try:
            if callable(self._on_open_terminal):
                self._on_open_terminal(node_id, addr)
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"open_terminal failed: {exc}")

    @pyqtSlot(str, str)
    def open_screen_mirror(self, node_id: str, addr: str):
        if not self._require_feature("allow_screen_mirror"):
            return
        try:
            if callable(self._on_open_screen):
                self._on_open_screen(node_id, addr)
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"open_screen_mirror failed: {exc}")

    def _ensure_hw_inspector_deployed(self, node_id: str):
        if node_id in self._hw_deployed_nodes:
            return
        self._hw_deployed_nodes.add(node_id)
        try:
            from worker.app_deployer import AppDeployer
            deployer = AppDeployer()
            worker_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "worker"))
            for fname in ("hardware_inspector.py", "compute_guard.py"):
                src_path = os.path.join(worker_dir, fname)
                if os.path.isfile(src_path):
                    for ch in deployer.build_deploy_chunks("device_agent", fname, src_path):
                        self.bridge.send_task(node_id, "app.deploy_chunk", ch)
        except Exception:
            pass

    @staticmethod
    def _hw_sys_path_preamble() -> str:
        return (
            "import os, sys\n"
            "_cwd = os.getcwd()\n"
            "_cands = [\n"
            "    os.path.join(_cwd, '.shac_apps', 'device_agent'),\n"
            "    os.path.join(os.path.dirname(_cwd), '.shac_apps', 'device_agent'),\n"
            "    os.path.join(os.path.dirname(os.path.dirname(_cwd)), '.shac_apps', 'device_agent'),\n"
            "    os.path.join(os.path.expanduser('~'), '.shac_apps', 'device_agent'),\n"
            "    _cwd,\n"
            "    os.path.dirname(_cwd),\n"
            "    os.path.dirname(os.path.dirname(_cwd)),\n"
            "]\n"
            "for _p in _cands:\n"
            "    if os.path.isdir(_p) and _p not in sys.path:\n"
            "        sys.path.insert(0, _p)\n"
        )

    @pyqtSlot(str)
    def request_hardware_snapshot(self, node_id: str):
        if not self._require_feature("allow_hardware_inspector"):
            self.hardware_snapshot_json.emit(json.dumps({
                "node_id": node_id,
                "error": "Hardware Inspector is disabled in user controls.",
            }))
            return
        if self.global_relay.has_node(node_id):
            tid = self.global_relay.send_task(node_id, "hardware.snapshot", {"step_id": "hw_snap"})
            if tid:
                self._hw_snap_tasks.add(tid)
            return
        if str(node_id).startswith("vps-"):
            self.hardware_snapshot_json.emit(json.dumps({
                "node_id": node_id,
                "error": "Global node is offline or reconnecting...",
            }))
            return
        self._ensure_hw_inspector_deployed(node_id)
        code = (
            "import json\n"
            + self._hw_sys_path_preamble()
            + "try:\n"
            "    from hardware_inspector import collect_hardware_snapshot\n"
            "except Exception:\n"
            "    from worker.hardware_inspector import collect_hardware_snapshot\n"
            "print(json.dumps(collect_hardware_snapshot(os.environ.get('SHAC_WORKSPACE', _cwd))))\n"
        )
        tid = self.bridge.send_task(node_id, "python.exec", {"code": code, "step_id": "hw_snap"})
        if tid:
            self._hw_snap_tasks.add(tid)

    @pyqtSlot(str, str, str)
    def send_hardware_control(self, node_id: str, command: str, params_json: str):
        if not self._require_feature("allow_hardware_control"):
            self.hardware_control_json.emit(json.dumps({
                "node_id": node_id,
                "ok": False,
                "error": "Hardware Control is disabled in user controls.",
            }))
            return
        self.user_controls.record_usage(is_agent_run=False)
        try:
            params = json.loads(params_json) if params_json else {}
        except Exception:
            params = {}
        if self.global_relay.has_node(node_id):
            tid = self.global_relay.send_task(
                node_id,
                "hardware.control",
                {"command": command, "params": params, "step_id": "hw_ctrl"},
            )
            if tid:
                self._hw_ctrl_tasks.add(tid)
            return
        self._ensure_hw_inspector_deployed(node_id)
        code = (
            "import json\n"
            + self._hw_sys_path_preamble()
            + "try:\n"
            "    from hardware_inspector import execute_hardware_control\n"
            "except Exception:\n"
            "    from worker.hardware_inspector import execute_hardware_control\n"
            f"res = execute_hardware_control({json.dumps(command)}, {json.dumps(params)}, os.environ.get('SHAC_WORKSPACE', _cwd))\n"
            "print(json.dumps(res))\n"
        )
        tid = self.bridge.send_task(node_id, "python.exec", {"code": code, "step_id": "hw_ctrl"})
        if tid:
            self._hw_ctrl_tasks.add(tid)

    @pyqtSlot(str)
    def set_theme(self, theme: str):
        clean = "dark" if theme == "dark" else "light"
        self._last_state["theme"] = clean
        if callable(self._on_theme_changed):
            self._on_theme_changed(clean)

    @pyqtSlot(str, str, str, str, str)
    def run_agent_loop(
        self,
        prompt: str,
        targets_json: str,
        model_id: str,
        mode: str,
        api_config_json: str,
    ):
        if not self._require_feature("allow_agent_studio"):
            self.agent_event_json.emit(json.dumps({
                "event": "loop_finished",
                "success": False,
                "summary": "Blocked by account policy or daily Agent Studio quota.",
            }))
            return
        self.user_controls.record_usage(is_agent_run=True)
        if self._active_loop is not None:
            self._active_loop.cancel()

        try:
            targets = json.loads(targets_json) if targets_json else []
        except Exception:
            targets = []
        try:
            api_cfg = json.loads(api_config_json) if api_config_json else {}
        except Exception:
            api_cfg = {}

        node_names = {
            n["id"]: n.get("name", n["id"])
            for n in self._last_state.get("active_nodes", [])
            if isinstance(n, dict) and n.get("id")
        }

        loop = SwarmAgentLoop(
            dispatch_fn=lambda nid, act, args: self.bridge.send_task(nid, act, args),
            emit_event=lambda evt: self.agent_event_json.emit(json.dumps(evt)),
        )
        self._active_loop = loop
        threading.Thread(
            target=loop.run,
            args=(prompt, targets, node_names, model_id, mode, api_cfg),
            daemon=True,
        ).start()

    @pyqtSlot()
    def stop_agent_loop(self):
        if self._active_loop is not None:
            self._active_loop.cancel()

    @pyqtSlot(str)
    def download_model(self, model_id: str):
        if not self._require_feature("allow_model_download"):
            return
        if self._download_worker is not None and self._download_worker.isRunning():
            return
        target_model = None
        for m in getattr(self._catalog, "models", []):
            if m.id == model_id:
                target_model = m
                break
        if target_model is None:
            self.model_download_json.emit(json.dumps({
                "model_id": model_id, "status": "error", "error": "Model not found in catalog"
            }))
            return

        weights_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "models", "weights")
        )
        os.makedirs(weights_dir, exist_ok=True)
        worker = ModelDownloadWorker(target_model, weights_dir)
        self._download_worker = worker

        def _on_prog(mid: str, pct: float, dl_mb: float, tot_mb: float, speed: str):
            self.model_download_json.emit(json.dumps({
                "model_id": mid,
                "status": "downloading",
                "percent": round(pct, 1),
                "downloaded_mb": round(dl_mb, 1),
                "total_mb": round(tot_mb, 1),
                "speed": speed,
            }))

        def _on_done(mid: str, ok: bool, err: str, _path: str):
            self.model_download_json.emit(json.dumps({
                "model_id": mid,
                "status": "done" if ok else "error",
                "percent": 100.0 if ok else 0.0,
                "error": err,
            }))

        worker.progress.connect(_on_prog)
        worker.finished.connect(_on_done)
        worker.start()

    @pyqtSlot()
    def cancel_download(self):
        if self._download_worker is not None:
            self._download_worker.cancel()

    @pyqtSlot(result=str)
    def list_models(self) -> str:
        items = []
        for m in getattr(self._catalog, "models", []):
            path = self._catalog.resolve_model_path(m)
            items.append({
                "id": m.id,
                "name": m.name,
                "tagline": m.tagline,
                "parameters": m.parameters,
                "size_formatted": m.size_formatted,
                "category": m.category,
                "quantization": m.quantization,
                "downloaded": bool(path and os.path.exists(path)),
            })
        return json.dumps(items)

    @pyqtSlot(result=str)
    def list_skills(self) -> str:
        skills = [
            {
                "id": s.get("id", ""),
                "name": s.get("name", ""),
                "description": s.get("description", ""),
                "category": s.get("category", "General"),
                "action": s.get("action", "python.exec"),
            }
            for s in self._skills.list_skills()
        ]
        return json.dumps(skills)

    @pyqtSlot(result=str)
    def get_desktop_update_state(self) -> str:
        return json.dumps(self._update_meta)

    @pyqtSlot()
    def check_desktop_update(self):
        def _bg():
            from gui_pyqt.desktop_updater import check_desktop_update
            res = check_desktop_update()
            self._update_meta = {**res, "installing": False, "progress": 0}
            self.update_state_json.emit(json.dumps(self._update_meta))

        threading.Thread(target=_bg, daemon=True).start()

    @pyqtSlot()
    def install_desktop_update(self):
        url = str(self._update_meta.get("url") or "")
        sha = str(self._update_meta.get("sha256") or "")
        if not url:
            return
        self._update_meta = {**self._update_meta, "installing": True, "progress": 1, "error": ""}
        self.update_state_json.emit(json.dumps(self._update_meta))

        def _bg():
            from PyQt6.QtWidgets import QApplication
            from gui_pyqt.desktop_updater import download_and_install_update

            def _on_prog(pct: int):
                self._update_meta = {**self._update_meta, "installing": True, "progress": pct}
                self.update_state_json.emit(json.dumps(self._update_meta))

            def _on_err(msg: str):
                self._update_meta = {**self._update_meta, "installing": False, "progress": 0, "error": msg}
                self.update_state_json.emit(json.dumps(self._update_meta))

            def _on_quit():
                QTimer.singleShot(300, QApplication.quit)

            download_and_install_update(url, sha, _on_prog, _on_err, _on_quit)

        threading.Thread(target=_bg, daemon=True).start()
