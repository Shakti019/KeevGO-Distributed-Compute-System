import asyncio
import uuid
from typing import Callable, Dict, Optional

from network.connection import Connection
from network.connection_pool import ConnectionPool
from network.transport import Transport


class ConnectionManager:
    """Manages named connections and pooled transports without sharing transport state."""

    def __init__(self, max_pool_per_endpoint: int = 8):
        self.connections: Dict[str, Connection] = {}
        self.transport_factories: Dict[str, Callable[[], Transport]] = {}
        self.pools: Dict[str, ConnectionPool] = {}
        self._max_pool_per_endpoint = max_pool_per_endpoint
        self._lock = asyncio.Lock()

    def register_transport(self, name: str, transport_or_factory) -> None:
        if callable(transport_or_factory) and not isinstance(transport_or_factory, Transport):
            factory = transport_or_factory
        else:
            transport_cls = type(transport_or_factory)
            factory = lambda: transport_cls()
        self.transport_factories[name] = factory
        self.pools[name] = ConnectionPool(factory, max_per_endpoint=self._max_pool_per_endpoint)

    async def connect(
        self,
        transport_name: str,
        address: str,
        connection_id: Optional[str] = None,
    ) -> Connection:
        if transport_name not in self.transport_factories:
            raise KeyError(f"Transport '{transport_name}' is not registered.")
        conn_id = connection_id or uuid.uuid4().hex
        transport = self.transport_factories[transport_name]()
        connection = Connection(transport, conn_id)
        await connection.connect(address)
        async with self._lock:
            existing = self.connections.get(conn_id)
            self.connections[conn_id] = connection
        if existing is not None:
            await existing.close()
        return connection

    def get_pool(self, transport_name: str) -> ConnectionPool:
        if transport_name not in self.pools:
            raise KeyError(f"Transport '{transport_name}' is not registered.")
        return self.pools[transport_name]

    async def send(self, connection_id: str, message) -> None:
        connection = await self.get_connection(connection_id)
        await connection.send(message)

    async def receive(self, connection_id: str):
        connection = await self.get_connection(connection_id)
        return await connection.receive()

    async def disconnect(self, connection_id: str) -> None:
        async with self._lock:
            connection = self.connections.pop(connection_id, None)
        if connection is None:
            raise KeyError(f"Connection '{connection_id}' does not exist.")
        await connection.close()

    async def get_connection(self, connection_id: str) -> Connection:
        async with self._lock:
            connection = self.connections.get(connection_id)
        if connection is None:
            raise KeyError(f"Connection '{connection_id}' does not exist.")
        return connection

    async def is_connected(self, connection_id: str) -> bool:
        async with self._lock:
            connection = self.connections.get(connection_id)
        return bool(connection and connection.connected)

    async def list_connections(self) -> list[str]:
        async with self._lock:
            return list(self.connections.keys())

    async def close_all(self) -> None:
        async with self._lock:
            conns = list(self.connections.values())
            self.connections.clear()
        for conn in conns:
            await conn.close()
        for pool in self.pools.values():
            await pool.close_all()
