import json
import os
import threading
import time
from typing import Any, Callable, Dict, Optional

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot

from models.agent_loop import SwarmAgentLoop
from models.catalog import ModelCatalog
from models.downloader import ModelDownloadWorker
from skills.skills_manager import SkillsManager


class WebBridgeAdapter(QObject):
    """Exposes SwarmBridge, SwarmAgentLoop, ModelCatalog, ModelDownloadWorker, and SkillsManager via QWebChannel."""

    state_json_changed = pyqtSignal(str)
    log_json_emitted = pyqtSignal(str)
    task_json_received = pyqtSignal(str)
    agent_event_json = pyqtSignal(str)
    model_download_json = pyqtSignal(str)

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

        self.bridge.state_updated.connect(self._handle_state_updated)
        self.bridge.log_emitted.connect(self._handle_log_emitted)
        self.bridge.task_response_received.connect(self._handle_task_received)

    def _handle_state_updated(self, state: Dict[str, Any]):
        merged = dict(state)
        merged["theme"] = self._last_state.get("theme", "light")
        self._last_state = merged
        self.state_json_changed.emit(json.dumps(merged))

    def _handle_log_emitted(self, level: str, message: str):
        payload = {
            "id": f"{time.time():.6f}",
            "ts": time.strftime("%H:%M:%S"),
            "level": level,
            "message": message,
        }
        self.log_json_emitted.emit(json.dumps(payload))

    def _handle_task_received(self, resp: Dict[str, Any]):
        if self._active_loop is not None:
            self._active_loop.on_task_response(resp)
        self.task_json_received.emit(json.dumps(resp))

    @pyqtSlot(result=str)
    def get_initial_state(self) -> str:
        return json.dumps(self._last_state)

    @pyqtSlot(str, int, str)
    def start_server(self, host: str, port: int, mode: str):
        self.bridge.start_server(host, port, mode)

    @pyqtSlot()
    def stop_server(self):
        self.bridge.stop_server()

    @pyqtSlot(str, result=str)
    def create_channel(self, endpoint: str) -> str:
        return self.bridge.create_channel(endpoint) or ""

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
        self.bridge.approve_node(request_id)

    @pyqtSlot(str)
    def reject_node(self, request_id: str):
        self.bridge.reject_node(request_id)

    @pyqtSlot(str, str, str, result=str)
    def send_task(self, target: str, action: str, args_json: str) -> str:
        try:
            args = json.loads(args_json) if args_json else {}
        except Exception:
            args = {}
        return self.bridge.send_task(target, action, args) or ""

    @pyqtSlot(str)
    def deploy_device_tab(self, target: str):
        try:
            self.bridge.deploy_device_tab(target)
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"deploy_device_tab failed: {exc}")

    @pyqtSlot(str)
    def deploy_ai_browser(self, target: str):
        try:
            self.bridge.deploy_ai_browser(target)
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"deploy_ai_browser failed: {exc}")

    @pyqtSlot(str, str)
    def open_terminal(self, node_id: str, addr: str):
        try:
            if callable(self._on_open_terminal):
                self._on_open_terminal(node_id, addr)
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"open_terminal failed: {exc}")

    @pyqtSlot(str, str)
    def open_screen_mirror(self, node_id: str, addr: str):
        try:
            if callable(self._on_open_screen):
                self._on_open_screen(node_id, addr)
        except Exception as exc:
            self._handle_log_emitted("ERROR", f"open_screen_mirror failed: {exc}")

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
