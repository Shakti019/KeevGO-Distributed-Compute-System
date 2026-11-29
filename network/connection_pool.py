from abc import ABC, abstractmethod
import asyncio
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from typing import Callable, Deque, Dict, Optional

from network.connection import Connection
from network.transport import Transport


class BaseConnectionPool(ABC):
    """Interface for endpoint-keyed connection pools."""

    @abstractmethod
    async def acquire(self, address: str) -> Connection:
        pass

    @abstractmethod
    async def release(self, address: str, connection: Connection) -> None:
        pass

    @abstractmethod
    async def close_all(self) -> None:
        pass


class ConnectionPool(BaseConnectionPool):
    """Async per-endpoint connection pool with health checks and bounded capacity."""

    def __init__(
        self,
        transport_factory: Callable[[], Transport],
        max_per_endpoint: int = 8,
        idle_ttl: float = 120.0,
    ):
        self._transport_factory = transport_factory
        self._max_per_endpoint = max(1, max_per_endpoint)
        self._idle_ttl = idle_ttl
        self._idle: Dict[str, Deque[Connection]] = defaultdict(deque)
        self._active_counts: Dict[str, int] = defaultdict(int)
        self._lock = asyncio.Lock()

    async def acquire(self, address: str) -> Connection:
        while True:
            stale: list[Connection] = []
            async with self._lock:
                bucket = self._idle[address]
                while bucket:
                    conn = bucket.popleft()
                    if conn.is_healthy(self._idle_ttl):
                        conn.in_use = True
                        self._active_counts[address] += 1
                        return conn
                    stale.append(conn)

                if self._active_counts[address] < self._max_per_endpoint:
                    self._active_counts[address] += 1
                    should_create = True
                else:
                    should_create = False

            for conn in stale:
                await conn.close()

            if should_create:
                conn = Connection(self._transport_factory())
                try:
                    await conn.connect(address)
                    conn.in_use = True
                    return conn
                except Exception:
                    async with self._lock:
                        self._active_counts[address] = max(0, self._active_counts[address] - 1)
                    await conn.close()
                    raise

            await asyncio.sleep(0.02)

    async def release(self, address: str, connection: Connection) -> None:
        should_close = False
        async with self._lock:
            connection.in_use = False
            self._active_counts[address] = max(0, self._active_counts[address] - 1)
            if (
                connection.is_healthy(self._idle_ttl)
                and len(self._idle[address]) < self._max_per_endpoint
            ):
                self._idle[address].append(connection)
            else:
                should_close = True

        if should_close:
            await connection.close()

    @asynccontextmanager
    async def connection(self, address: str):
        conn = await self.acquire(address)
        try:
            yield conn
        except Exception:
            await conn.close()
            raise
        finally:
            if conn.connected:
                await self.release(address, conn)
            else:
                async with self._lock:
                    conn.in_use = False
                    self._active_counts[address] = max(0, self._active_counts[address] - 1)

    def stats(self) -> Dict[str, Dict[str, int]]:
        return {
            addr: {
                "idle": len(self._idle[addr]),
                "active": self._active_counts[addr],
                "max": self._max_per_endpoint,
            }
            for addr in set(self._idle.keys()) | set(self._active_counts.keys())
        }

    async def close_all(self) -> None:
        async with self._lock:
            all_conns = [conn for bucket in self._idle.values() for conn in bucket]
            self._idle.clear()
            self._active_counts.clear()
        for conn in all_conns:
            await conn.close()
