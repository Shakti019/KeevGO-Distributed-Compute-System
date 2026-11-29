import time
import uuid
from typing import Optional, Union


class Connection:
    """Async connection wrapper over a Transport instance with pool lifecycle metadata."""

    def __init__(self, transport, connection_id: Optional[str] = None):
        self.transport = transport
        self.connection_id = connection_id or uuid.uuid4().hex
        self.node_id: Optional[str] = None
        self.channel_id: Optional[str] = None
        self.session_id: Optional[str] = None
        self.connected = False
        self.authenticated = False
        self.authorized = False
        self.in_use = False
        self.created_at = time.monotonic()
        self.last_used = self.created_at

    async def connect(self, address: str) -> None:
        await self.transport.connect(address)
        self.connected = True
        self.last_used = time.monotonic()

    async def send(self, message: Union[bytes, str]) -> None:
        if not self.connected:
            raise ConnectionError("Connection is not established.")
        await self.transport.send(message)
        self.last_used = time.monotonic()

    async def receive(self) -> Optional[bytes]:
        if not self.connected:
            raise ConnectionError("Connection is not established.")
        data = await self.transport.receive()
        if data is None:
            self.connected = False
        else:
            self.last_used = time.monotonic()
        return data

    def is_healthy(self, idle_ttl: float = 120.0) -> bool:
        if not self.connected or not getattr(self.transport, "connected", True):
            return False
        return (time.monotonic() - self.last_used) <= idle_ttl

    async def close(self) -> None:
        try:
            await self.transport.close()
        finally:
            self.connected = False
            self.in_use = False

    def __str__(self) -> str:
        return (
            f"Connection(id={self.connection_id}, node_id={self.node_id}, "
            f"channel_id={self.channel_id}, connected={self.connected}, "
            f"authenticated={self.authenticated}, authorized={self.authorized})"
        )
