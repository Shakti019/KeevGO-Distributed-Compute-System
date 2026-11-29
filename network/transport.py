from abc import ABC, abstractmethod
from dataclasses import dataclass
import ssl
from typing import Optional


@dataclass
class TLSConfig:
    """Optional TLS configuration for secure transport pipelines."""

    enabled: bool = False
    ca_file: Optional[str] = None
    cert_file: Optional[str] = None
    key_file: Optional[str] = None
    verify_hostname: bool = True
    server_hostname: Optional[str] = None

    def build_client_context(self) -> Optional[ssl.SSLContext]:
        if not self.enabled:
            return None
        context = ssl.create_default_context(
            ssl.Purpose.SERVER_AUTH,
            cafile=self.ca_file,
        )
        if not self.verify_hostname:
            context.check_hostname = False
            if not self.ca_file:
                context.verify_mode = ssl.CERT_NONE
        if self.cert_file and self.key_file:
            context.load_cert_chain(certfile=self.cert_file, keyfile=self.key_file)
        return context

    def build_server_context(self) -> Optional[ssl.SSLContext]:
        if not self.enabled or not self.cert_file or not self.key_file:
            return None
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.load_cert_chain(certfile=self.cert_file, keyfile=self.key_file)
        if self.ca_file:
            context.load_verify_locations(cafile=self.ca_file)
            context.verify_mode = ssl.CERT_REQUIRED
        return context


class Transport(ABC):
    """Abstract async transport interface for SHAC network connections."""

    @abstractmethod
    async def connect(self, address: str) -> None:
        pass

    @abstractmethod
    async def send(self, data: bytes) -> None:
        pass

    @abstractmethod
    async def receive(self) -> Optional[bytes]:
        pass

    @abstractmethod
    async def close(self) -> None:
        pass
