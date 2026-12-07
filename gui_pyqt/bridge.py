import asyncio
import threading
from PyQt6.QtCore import QObject, pyqtSignal, QTimer
from network.server import SHACServer
from network.channel import Channel
from network.lan_transport import LANTransport
from security.admin_auth import AdminAuth
from bootstrap.bootstrap_generator import BootstrapGenerator


class SwarmBridge(QObject):
    """
    Bridge connecting the background asyncio SHACServer thread 
    with the PyQt6 main thread via Qt signals.
    """
    log_emitted = pyqtSignal(str, str)         # (level, message)
    state_updated = pyqtSignal(dict)           # state metadata dictionary
    node_requested = pyqtSignal(str, str)      # (node_id, address)
    task_response_received = pyqtSignal(dict)  # task result dict
    _state_sync_requested = pyqtSignal()       # thread-safe trigger from asyncio thread

    def __init__(self):
        super().__init__()
        self.server = None
        self.channel = None
        self.loop = None
        self.loop_thread = None
        self.admin_auth = AdminAuth()
        self.admin_token = None
        self.admin_authenticated = False
        self.server_running = False
        self.auto_deploy_tab = False
        self._deployed_tab_nodes = set()
        self._global_relay = None
        self._state_sync_requested.connect(self.emit_state)

        self.poll_timer = QTimer()
        self.poll_timer.setInterval(1000)
        self.poll_timer.timeout.connect(self._on_poll_timer)

    def _on_poll_timer(self):
        if self.server_running:
            self.emit_state()

    def authenticate_admin(self, token: str) -> bool:
        if not self.admin_auth.exists():
            created_token = self.admin_auth.create()
            self.admin_token = created_token
            self.admin_authenticated = True
            return True
        
        self.admin_token = token
        self.admin_authenticated = self.admin_auth.verify(token)
        return self.admin_authenticated

    def start_server(self, host: str, port: int, mode: str = "lan"):
        if self.server_running:
            return

        def run_loop():
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
            
            listen_host = "0.0.0.0" if (host == "0.0.0.0" or not host) else host
            adv_host = LANTransport.get_lan_ip() if (host == "0.0.0.0" or not host) else host

            try:
                self.server = SHACServer(
                    host=listen_host,
                    port=port,
                    advertise_host=adv_host,
                    transport_type=mode,
                    admin_token=self.admin_token
                )
                self.server.on_state_change = lambda: self._state_sync_requested.emit()
                self.server.on_log_emitted = lambda level, msg: self.log_emitted.emit(level, msg)
                self.server.on_chat_received = lambda sender, text: self.log_emitted.emit("CHAT", f"{sender}: {text}")
                self.server.on_task_response = lambda resp: self.task_response_received.emit(resp)
                if self.channel:
                    self.server.channels[self.channel.channel_id] = self.channel
                    self.server.active_channel_id = self.channel.channel_id
                    self.server._save_persistent_channels()
                elif self.server.channels:
                    # Restore channel from persistent storage
                    self.channel = list(self.server.channels.values())[-1]

                self.loop.run_until_complete(self.server.start())
                self.server_running = True
                if not self.channel:
                    self.channel = Channel.create(transport_type=mode, endpoint=f"{adv_host}:{port}")
                    self.server.channels[self.channel.channel_id] = self.channel
                    self.server.active_channel_id = self.channel.channel_id
                    self.server._save_persistent_channels()
                self._state_sync_requested.emit()
                self.log_emitted.emit("SUCCESS", f"SHAC Server listening on {listen_host}:{port} (Advertising {adv_host}:{port})")

                self.loop.run_forever()
            except Exception as e:
                self.server_running = False
                self._state_sync_requested.emit()
                self.log_emitted.emit("ERROR", f"Failed to start server on port {port}: {e}")

        self.loop_thread = threading.Thread(target=run_loop, daemon=True)
        self.loop_thread.start()
        self.poll_timer.start()
        self.log_emitted.emit("INFO", f"SHAC Server starting on {host}:{port} ({mode.upper()})")

    def stop_server(self):
        if not self.server_running or not self.server or not self.loop:
            return

        self.poll_timer.stop()
        srv = self.server
        old_loop = self.loop
        old_thread = self.loop_thread
        async def _shutdown():
            if hasattr(srv, 'stop'):
                await srv.stop()
            old_loop.stop()

        fut = asyncio.run_coroutine_threadsafe(_shutdown(), old_loop)
        try:
            fut.result(timeout=2.0)
        except Exception:
            pass
        if old_thread and old_thread.is_alive():
            old_thread.join(timeout=1.5)
        self.server_running = False
        self._deployed_tab_nodes.clear()
        if srv and hasattr(srv, "_state_lock"):
            with srv._state_lock:
                srv.sessions.clear()
                srv.pending.clear()
        self.server = None
        self.loop = None
        self.loop_thread = None
        self.emit_state()
        self.log_emitted.emit("INFO", "SHAC Server stopped successfully.")

    def create_channel(self, endpoint: str):
        if not self.admin_token:
            self.log_emitted.emit("ERROR", "Admin authentication token required to create channel.")
            return None
        
        parts = endpoint.split(":")
        host_part = parts[0] if len(parts) > 0 else "0.0.0.0"
        port_part = parts[1] if len(parts) > 1 else "8765"

        if host_part in ("0.0.0.0", "127.0.0.1", "localhost", ""):
            actual_ip = LANTransport.get_lan_ip()
            if actual_ip:
                host_part = actual_ip

        resolved_endpoint = f"{host_part}:{port_part}"

        if self.channel is not None:
            self.channel.endpoint = resolved_endpoint
        else:
            self.channel = Channel.create(transport_type="auto", endpoint=resolved_endpoint)

        if self.server:
            self.server.channels[self.channel.channel_id] = self.channel
            self.server.active_channel_id = self.channel.channel_id
            self.server._save_persistent_channels()

        generator = BootstrapGenerator(self.channel, "")
        bootstrap_cmd = generator.generate()
        self.emit_state()
        self.log_emitted.emit("SUCCESS", f"Created Channel {self.channel.channel_id} for LAN endpoint {resolved_endpoint}")
        return bootstrap_cmd

    def approve_node(self, request_id: str):
        if self.server and self.loop:
            asyncio.run_coroutine_threadsafe(self.server.approve_pending(request_id), self.loop)
            self.log_emitted.emit("SUCCESS", f"Approved join request {request_id}")

    def reject_node(self, request_id: str):
        if self.server and self.loop:
            asyncio.run_coroutine_threadsafe(self.server.reject_pending(request_id), self.loop)
            self.log_emitted.emit("WARNING", f"Rejected join request {request_id}")

    def disconnect_node(self, node_id: str):
        self._deployed_tab_nodes.discard(node_id.strip().lower())
        if self._global_relay is not None and self._global_relay.has_node(node_id):
            self._global_relay.disconnect_node(node_id)
            return
        if self.server and self.loop:
            self.send_task(node_id, "device.uninstall", {"reason": "master_disconnect"})
            asyncio.run_coroutine_threadsafe(self.server.reject_pending(node_id), self.loop)
            self.log_emitted.emit("INFO", f"Disconnected & removed node {node_id}")

    def send_task(self, target_node: str, action: str, params: dict, task_id: str | None = None):
        import uuid
        resolved_task_id = task_id or uuid.uuid4().hex
        if self._global_relay is not None:
            if target_node and self._global_relay.has_node(target_node):
                return self._global_relay.send_task(target_node, action, params, task_id=resolved_task_id)
            if not target_node or target_node.lower() in ("all", "all nodes", ""):
                g_nodes = self._global_relay.get_active_nodes()
                for gn in g_nodes:
                    self._global_relay.send_task(gn["id"], action, params, task_id=resolved_task_id)
                if g_nodes and (not self.server or not self.loop or not self.channel):
                    return resolved_task_id

        if not self.server or not self.loop or not self.channel:
            self.log_emitted.emit("ERROR", "Cannot dispatch task: Server or active channel is offline.")
            return None

        target = None if target_node.lower() in ("all", "all nodes", "") else target_node
        asyncio.run_coroutine_threadsafe(
            self.server.send_task_from_master(
                self.channel.channel_id,
                self.channel.credential,
                target,
                action,
                params,
                task_id=resolved_task_id,
            ),
            self.loop
        )
        is_stream_noise = action.startswith(("screen.", "input.", "app.deploy_chunk")) or action in ("os.telemetry", "hardware.snapshot")
        if not is_stream_noise:
            self.log_emitted.emit("INFO", f"Dispatched task '{action}' ({params}) to target '{target_node}'")
        return resolved_task_id

    def deploy_device_tab(self, target_node: str):
        """Transfer worker/device_agent_tab.py, os_controller.py, and KeevGO logo assets to a connected device."""
        import os
        from worker.app_deployer import AppDeployer

        root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        bundle_files = [
            ("device_agent_tab.py", os.path.join(root_dir, "worker", "device_agent_tab.py")),
            ("os_controller.py", os.path.join(root_dir, "worker", "os_controller.py")),
            ("icon.ico", os.path.join(root_dir, "assets", "icon.ico")),
            ("icon.png", os.path.join(root_dir, "assets", "icon.png")),
        ]
        tab_path = bundle_files[0][1]
        if not os.path.isfile(tab_path):
            self.log_emitted.emit("ERROR", f"Device agent tab not found: {tab_path}")
            return

        deployer = AppDeployer()
        for entry_name, src_path in bundle_files:
            if os.path.isfile(src_path):
                for ch in deployer.build_deploy_chunks("device_agent", entry_name, src_path):
                    self.send_task(target_node, "app.deploy_chunk", ch)

        ep = (
            "Global Relay"
            if (self._global_relay is not None and self._global_relay.has_node(target_node))
            else (f"{self.server.advertise_host}:{self.server.port}" if self.server else "Master Gateway")
        )
        self.send_task(
            target_node,
            "app.launch",
            {"app_name": "device_agent", "filename": "device_agent_tab.py", "endpoint": ep},
        )
        self.log_emitted.emit("SUCCESS", f"Deployed & launched Device Agent Tab on '{target_node}'")

    def deploy_ai_browser(self, target_node: str):
        """Transfer the Hybrid AI Browser + Deep OS Executor bundle to a connected device."""
        import os
        from worker.app_deployer import AppDeployer

        root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        bundle_files = [
            ("ai_browser_engine.py", os.path.join(root_dir, "worker", "ai_browser_engine.py")),
            ("hybrid_executor.py", os.path.join(root_dir, "worker", "hybrid_executor.py")),
            ("os_controller.py", os.path.join(root_dir, "worker", "os_controller.py")),
            ("device_agent_tab.py", os.path.join(root_dir, "worker", "device_agent_tab.py")),
            ("icon.ico", os.path.join(root_dir, "assets", "icon.ico")),
            ("icon.png", os.path.join(root_dir, "assets", "icon.png")),
            ("ai_browser.py", os.path.join(root_dir, "worker", "ai_browser.py")),
        ]
        if not os.path.isfile(bundle_files[-1][1]):
            self.log_emitted.emit("ERROR", f"AI Browser app not found: {bundle_files[-1][1]}")
            return

        deployer = AppDeployer()
        for entry_name, src_path in bundle_files:
            if os.path.isfile(src_path):
                for ch in deployer.build_deploy_chunks("ai_browser", entry_name, src_path):
                    self.send_task(target_node, "app.deploy_chunk", ch)

        ep = (
            "Global Relay"
            if (self._global_relay is not None and self._global_relay.has_node(target_node))
            else (f"{self.server.advertise_host}:{self.server.port}" if self.server else "Master Gateway")
        )
        self.send_task(
            target_node,
            "app.launch",
            {"app_name": "ai_browser", "filename": "ai_browser.py", "endpoint": ep},
        )
        self.log_emitted.emit("SUCCESS", f"Deployed & launched Hybrid AI Browser on '{target_node}'")

    def stop_app(self, target_node: str, app_name: str):
        """Remotely stop a running worker UI app (device_agent or ai_browser)."""
        clean = "ai_browser" if app_name == "ai_browser" else "device_agent"
        self.send_task(target_node, "app.stop", {"app_name": clean})
        if clean == "device_agent":
            self._deployed_tab_nodes.discard((target_node or "").strip().lower())
        self.log_emitted.emit("INFO", f"Sent stop signal for '{clean}' on '{target_node}'")

    def send_chat(self, text: str):
        if self.server and self.loop:
            ch_id = self.channel.channel_id if self.channel else self.server.active_channel_id
            asyncio.run_coroutine_threadsafe(self.server.broadcast(ch_id, text), self.loop)
        if self._global_relay is not None:
            for gn in self._global_relay.get_active_nodes():
                self._global_relay.send_task(gn["id"], "chat.message", {"text": text})
        self.log_emitted.emit("CHAT", f"Master: {text}")

    def emit_state(self):
        active_nodes = []
        pending_nodes = []
        try:
            if self.server:
                # Thread-safe snapshot copy of active sessions and pending requests
                if hasattr(self.server, 'get_state_snapshot'):
                    sessions_snapshot, pending_snapshot = self.server.get_state_snapshot()
                else:
                    sessions_snapshot = list(getattr(self.server, 'sessions', []))
                    pending_snapshot = dict(getattr(self.server, 'pending', {}))
                for session in sessions_snapshot:
                    if getattr(session, 'accepted', False):
                        peer = ("127.0.0.1", 0)
                        if getattr(session, 'writer', None):
                            try:
                                peer = session.writer.get_extra_info('peername') or ("127.0.0.1", 0)
                            except Exception:
                                peer = ("127.0.0.1", 0)
                        addr_str = f"{peer[0]}:{peer[1]}" if peer else "N/A"
                        node_name = getattr(session, 'node_name', '') or getattr(session, 'node_id', '') or "NODE"
                        nid = getattr(session, 'node_id', '') or "NODE"
                        active_nodes.append({
                            "id": nid,
                            "name": node_name,
                            "addr": addr_str,
                            "status": "Accepted",
                            "capabilities": getattr(session, 'capabilities', {}) or {},
                        })
                        if self.auto_deploy_tab:
                            deploy_key = (node_name or nid).strip().lower()
                            if deploy_key not in self._deployed_tab_nodes:
                                self._deployed_tab_nodes.add(deploy_key)
                                self.deploy_device_tab(nid)

                # Pending requests snapshot already captured atomically above
                for req_id, req in pending_snapshot.items():
                    req_session = req.get("session")
                    peer_str = ""
                    if req_session and getattr(req_session, 'writer', None):
                        try:
                            p = req_session.writer.get_extra_info('peername')
                            if p:
                                peer_str = f"{p[0]}:{p[1]}"
                        except Exception:
                            pass
                    node_name = req.get('node_name', 'Remote Node')
                    channel_id = req.get('channel_id', '')
                    addr_display = f"{node_name} [{peer_str}] ({channel_id})" if peer_str else f"{node_name} ({channel_id})"
                    pending_nodes.append({
                        "id": req_id,
                        "name": node_name,
                        "addr": addr_display,
                        "status": "Pending"
                    })
        except Exception as ex:
            print(f"[BRIDGE ERROR in emit_state] {ex}", flush=True)

        state = {
            "server_running": self.server_running,
            "host": self.server.host if self.server else "",
            "port": self.server.port if self.server else 8765,
            "channel_id": self.channel.channel_id if self.channel else (getattr(self.server, 'active_channel_id', None) or "None"),
            "active_nodes": active_nodes,
            "pending_nodes": pending_nodes,
            "admin_authenticated": self.admin_authenticated
        }
        self.state_updated.emit(state)
