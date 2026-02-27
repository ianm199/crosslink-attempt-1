from __future__ import annotations

from crosslink.extractors.protocol import ClientExtractor, ServerExtractor
from crosslink.models import Language


class ExtractorRegistry:
    """
    Registry for server and client extractors.

    Extractors are registered per-language. The registry verifies that
    registered objects satisfy the ServerExtractor or ClientExtractor protocol
    at registration time using runtime_checkable isinstance checks.
    """

    def __init__(self) -> None:
        self._server_extractors: dict[Language, list[ServerExtractor]] = {}
        self._client_extractors: dict[Language, list[ClientExtractor]] = {}

    def register_server(self, extractor: ServerExtractor) -> None:
        """Register a server extractor. Raises TypeError if it doesn't satisfy the protocol."""
        if not isinstance(extractor, ServerExtractor):
            raise TypeError(
                f"{type(extractor).__name__} does not satisfy the ServerExtractor protocol"
            )
        self._server_extractors.setdefault(extractor.language, []).append(extractor)

    def register_client(self, extractor: ClientExtractor) -> None:
        """Register a client extractor. Raises TypeError if it doesn't satisfy the protocol."""
        if not isinstance(extractor, ClientExtractor):
            raise TypeError(
                f"{type(extractor).__name__} does not satisfy the ClientExtractor protocol"
            )
        self._client_extractors.setdefault(extractor.language, []).append(extractor)

    def get_server_extractors(self, language: Language) -> list[ServerExtractor]:
        """Return all server extractors for a language."""
        return self._server_extractors.get(language, [])

    def get_client_extractors(self, language: Language) -> list[ClientExtractor]:
        """Return all client extractors for a language."""
        return self._client_extractors.get(language, [])

    def supported_languages(self) -> set[Language]:
        """Return all languages that have at least one extractor registered."""
        return set(self._server_extractors.keys()) | set(self._client_extractors.keys())


def create_default_registry() -> ExtractorRegistry:
    """
    Create a registry with all built-in extractors registered.

    This is the single wiring point for all language extractors.
    """
    from crosslink.extractors.python import PythonClientExtractor, PythonServerExtractor
    from crosslink.extractors.go import GoClientExtractor, GoServerExtractor
    from crosslink.extractors.java import JavaClientExtractor, JavaServerExtractor
    from crosslink.extractors.csharp import CSharpClientExtractor, CSharpServerExtractor
    from crosslink.extractors.javascript import (
        JavaScriptClientExtractor,
        JavaScriptServerExtractor,
        TypeScriptClientExtractor,
        TypeScriptServerExtractor,
    )

    registry = ExtractorRegistry()

    registry.register_server(PythonServerExtractor())
    registry.register_client(PythonClientExtractor())

    registry.register_server(GoServerExtractor())
    registry.register_client(GoClientExtractor())

    registry.register_server(JavaServerExtractor())
    registry.register_client(JavaClientExtractor())

    registry.register_server(CSharpServerExtractor())
    registry.register_client(CSharpClientExtractor())

    registry.register_server(JavaScriptServerExtractor())
    registry.register_client(JavaScriptClientExtractor())

    registry.register_server(TypeScriptServerExtractor())
    registry.register_client(TypeScriptClientExtractor())

    return registry
