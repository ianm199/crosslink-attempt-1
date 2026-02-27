from __future__ import annotations

import pathlib

from crosslink.models import Language
from crosslink.parsing import ParserPool


def test_parse_python():
    pool = ParserPool()
    tree = pool.parse(b"x = 1\ndef hello(): pass\n", Language.PYTHON)
    assert tree.root_node.type == "module"


def test_parse_go():
    pool = ParserPool()
    tree = pool.parse(b"package main\nfunc main() {}\n", Language.GO)
    assert tree.root_node.type == "source_file"


def test_parse_java():
    pool = ParserPool()
    tree = pool.parse(b"class Foo { void bar() {} }\n", Language.JAVA)
    assert tree.root_node.type == "program"


def test_parse_javascript():
    pool = ParserPool()
    tree = pool.parse(b"const x = 1;\nfunction hello() {}\n", Language.JAVASCRIPT)
    assert tree.root_node.type == "program"


def test_parse_typescript():
    pool = ParserPool()
    tree = pool.parse(b"const x: number = 1;\nfunction hello(): void {}\n", Language.TYPESCRIPT)
    assert tree.root_node.type == "program"


def test_parse_csharp():
    pool = ParserPool()
    tree = pool.parse(b"namespace Foo { class Bar {} }\n", Language.CSHARP)
    assert tree.root_node.type == "compilation_unit"


def test_parser_caching():
    pool = ParserPool()
    parser_a = pool.get_parser(Language.PYTHON)
    parser_b = pool.get_parser(Language.PYTHON)
    assert parser_a is parser_b


def test_supported_languages():
    pool = ParserPool()
    supported = pool.supported_languages()
    assert supported == {
        Language.PYTHON,
        Language.GO,
        Language.JAVA,
        Language.JAVASCRIPT,
        Language.TYPESCRIPT,
        Language.CSHARP,
    }


def test_parse_toy_fixture():
    """
    Parse the gateway fixture file and verify the tree contains function definitions.
    """
    fixture_path = (
        pathlib.Path(__file__).parent / "fixtures" / "toy_microservices" / "gateway" / "app.py"
    )
    source = fixture_path.read_bytes()

    pool = ParserPool()
    tree = pool.parse(source, Language.PYTHON)

    assert tree.root_node.type == "module"

    function_names = []
    for child in tree.root_node.children:
        if child.type == "decorated_definition":
            for sub in child.children:
                if sub.type == "function_definition":
                    name_node = sub.child_by_field_name("name")
                    function_names.append(name_node.text.decode())
        elif child.type == "function_definition":
            name_node = child.child_by_field_name("name")
            function_names.append(name_node.text.decode())

    assert "get_users" in function_names
    assert "get_orders" in function_names
