"""Desktop Master WebSocket Relay Client for Global KeevGO Nodes."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from vps.tunnel_codec import decode_tunnel_frame, enable_tcp_nodelay, encode_tunnel_batch
import uuid


class MasterRelayClient:
    """Connects KeevGO Desktop to the VPS Global Relay as Master for a user channel."""

    def __init__(
        self,
        on_nodes_changed: Callable[[], None],
        on_task_response: Callable[[Dict[str, Any]], None],
        on_log: Callable[[str, str], None],
        on_scanner_state: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self._on_nodes_changed = on_nodes_changed
        self._on_task_response = on_task_response
        self._on_log = on_log
        self._on_scanner_state = on_scanner_state
        self._lock = threading.Lock()
        self._active_nodes: Dict[str, Dict[str, Any]] = {}
        self._pending_nodes: Dict[str, Dict[str, Any]] = {}
        self._ws: Any = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_ev = threading.Event()
        self._channel_id = ""
        self._relay_ws_url = ""

    def start(self, username_or_email: str, relay_http_url: str = "") -> None:
        clean = (username_or_email or "").strip().lower()
        if not clean:
            return
        slug = clean.split("@")[0] if "@" in clean else clean
        channel_id = f"user-{slug}"
        base = (relay_http_url or os.getenv("KEEVGO_RELAY_URL") or "http://187.55.162.65").strip().rstrip("/")
        ws_base = base.replace("https://", "wss://").replace("http://", "ws://")

        if self._thread and self._thread.is_alive() and self._channel_id == channel_id:
            return

        self.stop()
        self._channel_id = channel_id
        self._relay_ws_url = f"{ws_base}/ws/master/{channel_id}"
        self._stop_ev.clear()
        self._thread = threading.Thread(target=self._run_thread, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_ev.set()
        if self._loop and self._ws:
            try:
                asyncio.run_coroutine_threadsafe(self._ws.close(), self._loop)
            except Exception:
                pass
        with self._lock:
            self._active_nodes.clear()
            self._pending_nodes.clear()

    def has_node(self, node_id: str) -> bool:
        with self._lock:
            return node_id in self._active_nodes or node_id in self._pending_nodes

    def has_request(self, request_id: str) -> bool:
        if not request_id:
            return False
        with self._lock:
            if request_id in self._pending_nodes:
                return True
            return any(v.get("node_id") == request_id for v in self._pending_nodes.values())

    def get_active_nodes(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._active_nodes.values())

    def get_pending_nodes(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._pending_nodes.values())

    def approve_node(self, request_id: str) -> bool:
        with self._lock:
            req = self._pending_nodes.pop(request_id, None)
            if not req:
                for k, v in list(self._pending_nodes.items()):
                    if v.get("node_id") == request_id:
                        req = self._pending_nodes.pop(k)
                        break
            if not req and request_id in self._active_nodes:
                act = self._active_nodes[request_id]
                req = {"id": request_id, "node_id": request_id, "name": act.get("name", request_id), "capabilities": act.get("capabilities") or {}}
            if not req and request_id.startswith("vps-"):
                req = {"id": request_id, "node_id": request_id, "name": request_id, "capabilities": {}}
            if not req:
                return False
            nid = str(req["node_id"])
            self._active_nodes[nid] = {
                "id": nid,
                "name": req.get("name", nid),
                "addr": "global-relay",
                "capabilities": req.get("capabilities") or {"os": req.get("os", "linux"), "gpu_count": 0},
            }
        self._send_json({"type": "join_approved", "node_id": nid, "request_id": str(req.get("id") or request_id)})
        self._on_log("SUCCESS", f"Approved global node '{req.get('name', nid)}' ({nid})")
        self._on_nodes_changed()
        return True

    def reject_node(self, request_id: str) -> bool:
        with self._lock:
            req = self._pending_nodes.pop(request_id, None)
            if not req:
                for k, v in list(self._pending_nodes.items()):
                    if v.get("node_id") == request_id:
                        req = self._pending_nodes.pop(k)
                        break
            if not req:
                return False
            nid = str(req["node_id"])
        self._send_json({"type": "join_rejected", "node_id": nid, "request_id": str(req.get("id") or request_id)})
        self._on_log("INFO", f"Rejected global node '{req.get('name', nid)}'")
        self._on_nodes_changed()
        return True

    def disconnect_node(self, node_id: str) -> bool:
        with self._lock:
            node = self._active_nodes.pop(node_id, None)
        if not node:
            return False
        # 1. Tell worker to perform zero-trace self-uninstall (remove bundle, startup key, HUD, exe)
        self.send_task(node_id, "device.uninstall", {"reason": "master_disconnect"})
        # 2. Revoke VPS approval & close worker WebSocket
        self._send_json({"type": "join_rejected", "node_id": node_id, "request_id": node_id})
        self._on_log("INFO", f"Disconnected & removed global node '{node.get('name', node_id)}' ({node_id})")
        self._on_nodes_changed()
        return True

    def send_task(self, node_id: str, action: str, args: Dict[str, Any], task_id: Optional[str] = None) -> str:
        tid = task_id or f"g-{uuid.uuid4().hex[:8]}"
        self._send_json({
            "type": "task_request",
            "node_id": node_id,
            "task_id": tid,
            "action": action,
            "arguments": args or {},
        })
        return tid

    def request_scanner_scan(self) -> None:
        self._send_json({"type": "scanner_scan"})

    def send_scanner_wake(self, node_id: str, mac_addr: str = "") -> None:
        self._send_json({"type": "scanner_wake", "node_id": node_id, "mac_addr": mac_addr})

    def _send_json(self, payload: Dict[str, Any]) -> None:
        if self._loop and self._ws:
            try:
                asyncio.run_coroutine_threadsafe(
                    self._ws.send(encode_tunnel_batch([payload])), self._loop
                )
            except Exception:
                pass

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._ws_loop())
        finally:
            loop.close()

    async def _ws_loop(self) -> None:
        try:
            import websockets  # type: ignore
        except Exception as exc:
            self._on_log("ERROR", f"Global Gateway Relay disabled: missing 'websockets' ({exc})")
            return

        while not self._stop_ev.is_set():
            try:
                async with websockets.connect(self._relay_ws_url, ping_interval=30, ping_timeout=60) as ws:
                    enable_tcp_nodelay(ws)
                    self._ws = ws
                    self._on_log("INFO", f"Global Gateway Relay online ({self._channel_id})")
                    async for raw in ws:
                        if self._stop_ev.is_set():
                            break
                        try:
                            msgs = decode_tunnel_frame(raw)
                        except Exception:
                            continue
                        for msg in msgs:
                            mtype = msg.get("type")
                            nid = str(msg.get("node_id") or "")
                            if mtype == "worker_join_request" and nid:
                                req_id = str(msg.get("request_id") or f"req-{nid}")
                                with self._lock:
                                    self._active_nodes.pop(nid, None)
                                    self._pending_nodes[req_id] = {
                                        "id": req_id,
                                        "request_id": req_id,
                                        "node_id": nid,
                                        "name": str(msg.get("name") or nid),
                                        "os": str(msg.get("os") or "linux"),
                                        "addr": "global-relay",
                                        "capabilities": msg.get("capabilities") or {},
                                    }
                                self._on_log("INFO", f"Global join request from {msg.get('name', nid)} ({nid})")
                                self._on_nodes_changed()
                            elif mtype == "worker_hello" and nid:
                                with self._lock:
                                    self._active_nodes[nid] = {
                                        "id": nid,
                                        "name": str(msg.get("name") or nid),
                                        "addr": "global-relay",
                                        "capabilities": msg.get("capabilities") or {},
                                    }
                                self._on_nodes_changed()
                            elif mtype == "worker_offline" and nid:
                                with self._lock:
                                    self._active_nodes.pop(nid, None)
                                    for rk in [k for k, v in self._pending_nodes.items() if v.get("node_id") == nid]:
                                        self._pending_nodes.pop(rk, None)
                                self._on_nodes_changed()
                            elif mtype == "task_response":
                                self._on_task_response(msg)
                            elif mtype == "scanner_state" and self._on_scanner_state is not None:
                                self._on_scanner_state(msg)
            except Exception as exc:
                self._ws = None
                self._on_log("WARN", f"Global Gateway Relay reconnecting ({exc})")
                if not self._stop_ev.is_set():
                    await asyncio.sleep(4)
