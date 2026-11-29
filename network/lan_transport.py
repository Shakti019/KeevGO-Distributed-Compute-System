import asyncio
import socket
from typing import Optional, Union

from network.transport import TLSConfig, Transport


class LANTransport(Transport):
    """Async TCP/TLS LAN transport implementing the Transport interface."""

    @staticmethod
    def get_lan_ips():
        ips = []
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                ips.append(ip)
        except Exception:
            pass
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

        try:
            hostname = socket.gethostname()
            for ip in socket.gethostbyname_ex(hostname)[2]:
                if not ip.startswith("127.") and ip not in ips:
                    ips.append(ip)
        except Exception:
            pass

        return ips if ips else ["127.0.0.1"]

    @staticmethod
    def get_lan_ip():
        ips = LANTransport.get_lan_ips()
        return ips[0] if ips else "127.0.0.1"

    @staticmethod
    def parse_address(address: str) -> tuple[str, int]:
        if address.startswith("["):
            host_part, port_part = address.rsplit(":", 1)
            return host_part.strip("[]"), int(port_part)
        host, port = address.rsplit(":", 1)
        return host, int(port)

    def __init__(self, tls_config: Optional[TLSConfig] = None, connect_timeout: float = 15.0):
        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self.connected = False
        self.remote_address: Optional[str] = None
        self.tls_config = tls_config or TLSConfig(enabled=False)
        self.connect_timeout = connect_timeout
        self._write_lock = asyncio.Lock()

    async def connect(self, address: str) -> None:
        if self.connected:
            raise RuntimeError("LAN connection is already established.")
        host, port = self.parse_address(address)
        ssl_context = self.tls_config.build_client_context()
        server_hostname = (self.tls_config.server_hostname or host) if ssl_context else None
        try:
            self.reader, self.writer = await asyncio.wait_for(
                asyncio.open_connection(
                    host,
                    port,
                    ssl=ssl_context,
                    server_hostname=server_hostname,
                ),
                timeout=self.connect_timeout,
            )
            self.connected = True
            self.remote_address = address
        except ConnectionRefusedError as exc:
            raise ConnectionError(f"Connection to {host}:{port} refused.") from exc
        except (TimeoutError, asyncio.TimeoutError) as exc:
            raise TimeoutError(f"Connection to {host}:{port} timed out.") from exc

    async def send(self, data: Union[bytes, str]) -> None:
        if not self.connected or self.writer is None:
            raise ConnectionError("LAN connection is not established.")
        payload = data.encode("utf-8") if isinstance(data, str) else data
        if not payload.endswith(b"\n"):
            payload += b"\n"
        async with self._write_lock:
            self.writer.write(payload)
            await self.writer.drain()

    async def receive(self) -> Optional[bytes]:
        if not self.connected or self.reader is None:
            raise ConnectionError("LAN connection is not established.")
        data = await self.reader.readline()
        if not data:
            self.connected = False
            return None
        return data.rstrip(b"\r\n")

    async def close(self) -> None:
        if self.writer is not None:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass
        self.connected = False
        self.reader = None
        self.writer = None
