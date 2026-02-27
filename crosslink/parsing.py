from __future__ import annotations

from typing import Any

import tree_sitter
import tree_sitter_python
import tree_sitter_go
import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_typescript
import tree_sitter_c_sharp

from crosslink.models import Language

_LANGUAGE_MODULES: dict[Language, Any] = {
    Language.PYTHON: tree_sitter_python,
    Language.GO: tree_sitter_go,
    Language.JAVA: tree_sitter_java,
    Language.JAVASCRIPT: tree_sitter_javascript,
    Language.CSHARP: tree_sitter_c_sharp,
}


def _get_language_capsule(language: Language) -> tree_sitter.Language:
    """
    Return the tree-sitter Language object for the given Language enum value.

    TypeScript requires special handling because tree_sitter_typescript exposes
    language_typescript() rather than language().
    """
    if language is Language.TYPESCRIPT:
        return tree_sitter.Language(tree_sitter_typescript.language_typescript())
    module = _LANGUAGE_MODULES[language]
    return tree_sitter.Language(module.language())


class ParserPool:
    """
    Provides tree-sitter Parser instances for each supported language.

    Parsers are created lazily and cached. Thread-safe for read-only parsing.
    """

    def __init__(self) -> None:
        self._parsers: dict[Language, tree_sitter.Parser] = {}

    def get_parser(self, language: Language) -> tree_sitter.Parser:
        """
        Get or create a tree-sitter parser for the given language.
        """
        if language not in self._parsers:
            lang = _get_language_capsule(language)
            parser = tree_sitter.Parser(lang)
            self._parsers[language] = parser
        return self._parsers[language]

    def parse(self, source_code: bytes, language: Language) -> tree_sitter.Tree:
        """
        Parse source code and return the syntax tree.
        """
        parser = self.get_parser(language)
        return parser.parse(source_code)

    def supported_languages(self) -> set[Language]:
        """
        Return all languages this pool can parse.
        """
        return set(_LANGUAGE_MODULES.keys()) | {Language.TYPESCRIPT}
