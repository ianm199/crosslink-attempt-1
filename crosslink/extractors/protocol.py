from __future__ import annotations

from typing import Protocol, runtime_checkable

from crosslink.models import Call, Endpoint, Language


@runtime_checkable
class ServerExtractor(Protocol):
    """Extracts HTTP/gRPC endpoints that a service exposes."""

    language: Language

    def extract_endpoints(self, source_code: bytes, file_path: str) -> list[Endpoint]:
        ...


@runtime_checkable
class ClientExtractor(Protocol):
    """Extracts outbound HTTP/gRPC calls that a service makes."""

    language: Language

    def extract_calls(self, source_code: bytes, file_path: str) -> list[Call]:
        ...
