"""Low-latency VPS tunnel codec: TCP_NODELAY, priority lanes, zlib compression, and micro-batching."""

from __future__ import annotations

import asyncio
import base64
import json
import socket
import zlib
from typing import Any, Awaitable, Callable, Dict, List

HIGH_PRIORITY_ACTIONS = ("input.", "task.cancel", "device.uninstall", "ping", "pong")
HIGH_PRIORITY_TYPES = ("join_approved", "join_rejected", "worker_hello", "worker_join_request", "ping", "pong")


def enable_tcp_nodelay(ws: Any) -> None:
    """Disable Nagle's algorithm on a connected WebSocket transport for instant packet flush."""
    try:
        tr = getattr(ws, "transport", None)
        sock = tr.get_extra_info("socket") if tr is not None else None
        if sock is not None:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except Exception:
        pass


def encode_tunnel_batch(items: List[Dict[str, Any]]) -> str:
    """Encode 1+ messages into a fast zlib-compressed envelope if beneficial."""
    if len(items) == 1:
        raw = json.dumps(items[0], separators=(",", ":"))
        if len(raw) < 1536 or items[0].get("action") == "screen.frame":
            return raw
        comp = zlib.compress(raw.encode("utf-8"), level=1)
        if len(comp) + 32 < len(raw):
            return json.dumps({
                "type": "tunnel_z",
                "d": base64.b64encode(comp).decode("ascii"),
            }, separators=(",", ":"))
        return raw

    raw_batch = json.dumps({"type": "tunnel_batch", "items": items}, separators=(",", ":"))
    if len(raw_batch) >= 1536:
        comp = zlib.compress(raw_batch.encode("utf-8"), level=1)
        if len(comp) + 32 < len(raw_batch):
            return json.dumps({
                "type": "tunnel_z",
                "d": base64.b64encode(comp).decode("ascii"),
            }, separators=(",", ":"))
    return raw_batch


def decode_tunnel_frame(raw: str) -> List[Dict[str, Any]]:
    """Decode plain JSON, zlib-compressed envelope, or micro-batch into a list of message dicts."""
    msg = json.loads(raw)
    if not isinstance(msg, dict):
        return []
    mtype = msg.get("type")
    if mtype == "tunnel_z":
        comp = base64.b64decode(msg["d"])
        inner = json.loads(zlib.decompress(comp).decode("utf-8"))
        if isinstance(inner, dict) and inner.get("type") == "tunnel_batch":
            return [x for x in (inner.get("items") or []) if isinstance(x, dict)]
        return [inner] if isinstance(inner, dict) else []
    if mtype == "tunnel_batch":
        return [x for x in (msg.get("items") or []) if isinstance(x, dict)]
    return [msg]


class MicroBatchSender:
    """Coalesces non-urgent frames over an 18ms window while flushing high-priority frames at 0ms."""

    def __init__(
        self,
        send_fn: Callable[[str], Awaitable[None]],
        send_lock: asyncio.Lock,
        window_ms: float = 18.0,
        max_batch: int = 12,
    ):
        self._send_fn = send_fn
        self._lock = send_lock
        self._window_s = window_ms / 1000.0
        self._max_batch = max_batch
        self._queue: List[Dict[str, Any]] = []
        self._flush_task: asyncio.Task | None = None

    @staticmethod
    def is_high_priority(msg: Dict[str, Any]) -> bool:
        mtype = str(msg.get("type") or "")
        act = str(msg.get("action") or "")
        return mtype in HIGH_PRIORITY_TYPES or act.startswith(HIGH_PRIORITY_ACTIONS)

    async def send(self, msg: Dict[str, Any]) -> None:
        if self.is_high_priority(msg):
            payload = encode_tunnel_batch([msg])
            async with self._lock:
                await self._send_fn(payload)
            return

        self._queue.append(msg)
        if len(self._queue) >= self._max_batch:
            await self.flush()
            return
        if self._flush_task is None or self._flush_task.done():
            self._flush_task = asyncio.create_task(self._delayed_flush())

    async def _delayed_flush(self) -> None:
        await asyncio.sleep(self._window_s)
        await self.flush()

    async def flush(self) -> None:
        if not self._queue:
            return
        batch = self._queue[: self._max_batch]
        del self._queue[: self._max_batch]
        payload = encode_tunnel_batch(batch)
        async with self._lock:
            await self._send_fn(payload)

    def close(self) -> None:
        if self._flush_task is not None and not self._flush_task.done():
            self._flush_task.cancel()
        self._queue.clear()
