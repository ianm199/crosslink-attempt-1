from __future__ import annotations

import pytest

from crosslink.extractors.registry import ExtractorRegistry, create_default_registry
from crosslink.models import Call, CallType, Endpoint, HttpMethod, Language


class MockServerExtractor:
    """Minimal implementation satisfying the ServerExtractor protocol."""

    language = Language.PYTHON

    def extract_endpoints(self, source_code: bytes, file_path: str) -> list[Endpoint]:
        return []


class MockClientExtractor:
    """Minimal implementation satisfying the ClientExtractor protocol."""

    language = Language.PYTHON

    def extract_calls(self, source_code: bytes, file_path: str) -> list[Call]:
        return []


class MockGoServerExtractor:
    """Server extractor for Go, used to test multi-language filtering."""

    language = Language.GO

    def extract_endpoints(self, source_code: bytes, file_path: str) -> list[Endpoint]:
        return []


class MockGoClientExtractor:
    """Client extractor for Go, used to test multi-language filtering."""

    language = Language.GO

    def extract_calls(self, source_code: bytes, file_path: str) -> list[Call]:
        return []


class InvalidExtractor:
    """Object that satisfies neither protocol."""

    pass


def test_register_valid_server_extractor() -> None:
    registry = ExtractorRegistry()
    extractor = MockServerExtractor()
    registry.register_server(extractor)
    result = registry.get_server_extractors(Language.PYTHON)
    assert len(result) == 1
    assert result[0] is extractor


def test_register_valid_client_extractor() -> None:
    registry = ExtractorRegistry()
    extractor = MockClientExtractor()
    registry.register_client(extractor)
    result = registry.get_client_extractors(Language.PYTHON)
    assert len(result) == 1
    assert result[0] is extractor


def test_register_invalid_server_extractor() -> None:
    registry = ExtractorRegistry()
    with pytest.raises(TypeError):
        registry.register_server(InvalidExtractor())


def test_register_invalid_client_extractor() -> None:
    registry = ExtractorRegistry()
    with pytest.raises(TypeError):
        registry.register_client(InvalidExtractor())


def test_get_extractors_by_language() -> None:
    """Register extractors for multiple languages, verify filtering returns only the requested language."""
    registry = ExtractorRegistry()
    py_server = MockServerExtractor()
    go_server = MockGoServerExtractor()
    py_client = MockClientExtractor()
    go_client = MockGoClientExtractor()

    registry.register_server(py_server)
    registry.register_server(go_server)
    registry.register_client(py_client)
    registry.register_client(go_client)

    py_servers = registry.get_server_extractors(Language.PYTHON)
    assert len(py_servers) == 1
    assert py_servers[0] is py_server

    go_servers = registry.get_server_extractors(Language.GO)
    assert len(go_servers) == 1
    assert go_servers[0] is go_server

    py_clients = registry.get_client_extractors(Language.PYTHON)
    assert len(py_clients) == 1
    assert py_clients[0] is py_client

    go_clients = registry.get_client_extractors(Language.GO)
    assert len(go_clients) == 1
    assert go_clients[0] is go_client


def test_supported_languages() -> None:
    registry = ExtractorRegistry()
    assert registry.supported_languages() == set()

    registry.register_server(MockServerExtractor())
    assert registry.supported_languages() == {Language.PYTHON}

    registry.register_client(MockGoClientExtractor())
    assert registry.supported_languages() == {Language.PYTHON, Language.GO}


def test_empty_registry() -> None:
    registry = ExtractorRegistry()
    assert registry.get_server_extractors(Language.PYTHON) == []
    assert registry.get_client_extractors(Language.PYTHON) == []
    assert registry.supported_languages() == set()


def test_create_default_registry() -> None:
    registry = create_default_registry()
    assert isinstance(registry, ExtractorRegistry)
