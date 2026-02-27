"""Tests for the directory scanner."""

from __future__ import annotations

import os
import pathlib
import tempfile

import pytest

from crosslink.db import Database
from crosslink.extractors.registry import ExtractorRegistry
from crosslink.models import (
    Call,
    CallType,
    Endpoint,
    Framework,
    HttpMethod,
    Language,
)
from crosslink.scanner import (
    Scanner,
    _collect_source_files,
    _detect_framework,
    _detect_language,
    _is_generated_file,
)


class StubServerExtractor:
    """Stub that returns a fixed endpoint when it sees a Flask route decorator."""

    language = Language.PYTHON

    def extract_endpoints(
        self, source_code: bytes, file_path: str
    ) -> list[Endpoint]:
        if "app.route" in source_code.decode():
            return [
                Endpoint(
                    service_id=0,
                    method=HttpMethod.GET,
                    route="/test",
                    source_file=file_path,
                    line_number=1,
                )
            ]
        return []


class StubClientExtractor:
    """Stub that returns a fixed call when it sees requests.get."""

    language = Language.PYTHON

    def extract_calls(
        self, source_code: bytes, file_path: str
    ) -> list[Call]:
        if "requests.get" in source_code.decode():
            return [
                Call(
                    service_id=0,
                    target="http://other-service:8080/data",
                    source_file=file_path,
                    line_number=1,
                    call_type=CallType.HTTP,
                    http_method=HttpMethod.GET,
                )
            ]
        return []


class StubGoServerExtractor:
    """Stub server extractor for Go files."""

    language = Language.GO

    def extract_endpoints(
        self, source_code: bytes, file_path: str
    ) -> list[Endpoint]:
        if "r.GET" in source_code.decode():
            return [
                Endpoint(
                    service_id=0,
                    method=HttpMethod.GET,
                    route="/users",
                    source_file=file_path,
                    line_number=1,
                )
            ]
        return []


class StubGoClientExtractor:
    """Stub client extractor for Go files."""

    language = Language.GO

    def extract_calls(
        self, source_code: bytes, file_path: str
    ) -> list[Call]:
        if "http.Get" in source_code.decode():
            return [
                Call(
                    service_id=0,
                    target="http://auth-service:8082/validate",
                    source_file=file_path,
                    line_number=1,
                    call_type=CallType.HTTP,
                    http_method=HttpMethod.GET,
                )
            ]
        return []


class StubJavaServerExtractor:
    """Stub server extractor for Java files."""

    language = Language.JAVA

    def extract_endpoints(
        self, source_code: bytes, file_path: str
    ) -> list[Endpoint]:
        if "@GetMapping" in source_code.decode():
            return [
                Endpoint(
                    service_id=0,
                    method=HttpMethod.GET,
                    route="/orders",
                    source_file=file_path,
                    line_number=1,
                )
            ]
        return []


class StubJavaClientExtractor:
    """Stub client extractor for Java files."""

    language = Language.JAVA

    def extract_calls(
        self, source_code: bytes, file_path: str
    ) -> list[Call]:
        content = source_code.decode()
        calls: list[Call] = []
        if "inventory-service" in content:
            calls.append(
                Call(
                    service_id=0,
                    target="http://inventory-service:8083/inventory",
                    source_file=file_path,
                    line_number=1,
                    call_type=CallType.HTTP,
                    http_method=HttpMethod.GET,
                )
            )
        if "user-service" in content:
            calls.append(
                Call(
                    service_id=0,
                    target="http://user-service:8080/users",
                    source_file=file_path,
                    line_number=1,
                    call_type=CallType.HTTP,
                    http_method=HttpMethod.GET,
                )
            )
        return calls


class StubCSharpServerExtractor:
    """Stub server extractor for C# files."""

    language = Language.CSHARP

    def extract_endpoints(
        self, source_code: bytes, file_path: str
    ) -> list[Endpoint]:
        if "[HttpGet" in source_code.decode():
            return [
                Endpoint(
                    service_id=0,
                    method=HttpMethod.GET,
                    route="/validate",
                    source_file=file_path,
                    line_number=1,
                )
            ]
        return []


class StubJSServerExtractor:
    """Stub server extractor for JavaScript files."""

    language = Language.JAVASCRIPT

    def extract_endpoints(
        self, source_code: bytes, file_path: str
    ) -> list[Endpoint]:
        if "app.get" in source_code.decode():
            return [
                Endpoint(
                    service_id=0,
                    method=HttpMethod.GET,
                    route="/inventory",
                    source_file=file_path,
                    line_number=1,
                )
            ]
        return []


def _make_registry_with_stubs() -> ExtractorRegistry:
    """Build a registry populated with all stub extractors for testing."""
    registry = ExtractorRegistry()
    registry.register_server(StubServerExtractor())
    registry.register_client(StubClientExtractor())
    registry.register_server(StubGoServerExtractor())
    registry.register_client(StubGoClientExtractor())
    registry.register_server(StubJavaServerExtractor())
    registry.register_client(StubJavaClientExtractor())
    registry.register_server(StubCSharpServerExtractor())
    registry.register_server(StubJSServerExtractor())
    return registry


@pytest.fixture
def db():
    """Provide a fresh in-memory database for each test."""
    database = Database(":memory:")
    yield database
    database.close()


@pytest.fixture
def registry():
    """Provide a registry with stub extractors."""
    return _make_registry_with_stubs()


@pytest.fixture
def toy_microservices_path() -> pathlib.Path:
    return pathlib.Path(__file__).parent / "fixtures" / "toy_microservices"


def test_discover_services(toy_microservices_path, db, registry):
    """Scanning the toy_microservices fixture should find all 5 services."""
    scanner = Scanner(registry, db)
    result = scanner.scan(str(toy_microservices_path))

    service_names = {s.name for s in result.services}
    assert len(result.services) == 5
    assert service_names == {
        "gateway",
        "user-service",
        "order-service",
        "auth-service",
        "inventory-service",
    }

    by_name = {s.name: s for s in result.services}
    assert by_name["gateway"].language is Language.PYTHON
    assert by_name["gateway"].framework is Framework.FLASK
    assert by_name["user-service"].language is Language.GO
    assert by_name["user-service"].framework is Framework.GIN
    assert by_name["order-service"].language is Language.JAVA
    assert by_name["order-service"].framework is Framework.SPRING_BOOT
    assert by_name["auth-service"].language is Language.CSHARP
    assert by_name["auth-service"].framework is Framework.ASPNET_CORE
    assert by_name["inventory-service"].language is Language.JAVASCRIPT
    assert by_name["inventory-service"].framework is Framework.EXPRESS


def test_scan_extracts_endpoints(toy_microservices_path, db, registry):
    """Scanning should produce endpoints via the stub extractors."""
    scanner = Scanner(registry, db)
    result = scanner.scan(str(toy_microservices_path))

    assert len(result.endpoints) > 0

    db_endpoints = db.get_all_endpoints()
    assert len(db_endpoints) == len(result.endpoints)

    routes = {ep.route for ep in result.endpoints}
    assert "/test" in routes
    assert "/users" in routes
    assert "/orders" in routes
    assert "/validate" in routes
    assert "/inventory" in routes


def test_scan_extracts_calls(toy_microservices_path, db, registry):
    """Scanning should produce calls via the stub extractors."""
    scanner = Scanner(registry, db)
    result = scanner.scan(str(toy_microservices_path))

    assert len(result.calls) > 0

    db_calls = db.get_all_calls()
    assert len(db_calls) == len(result.calls)

    targets = {c.target for c in result.calls}
    assert "http://other-service:8080/data" in targets
    assert "http://auth-service:8082/validate" in targets


def test_exclude_directories(db, registry):
    """Directories in the exclude list should be skipped during scanning."""
    with tempfile.TemporaryDirectory() as tmpdir:
        svc_dir = os.path.join(tmpdir, "my-service")
        os.makedirs(svc_dir)
        with open(os.path.join(svc_dir, "app.py"), "w") as f:
            f.write("from flask import Flask\napp = Flask(__name__)\n")

        excluded_dir = os.path.join(tmpdir, "node_modules")
        os.makedirs(excluded_dir)
        with open(os.path.join(excluded_dir, "index.js"), "w") as f:
            f.write("const express = require('express');\n")

        git_dir = os.path.join(tmpdir, ".git")
        os.makedirs(git_dir)
        with open(os.path.join(git_dir, "config.py"), "w") as f:
            f.write("from flask import Flask\n")

        scanner = Scanner(registry, db)
        result = scanner.scan(tmpdir)

        service_names = {s.name for s in result.services}
        assert "my-service" in service_names
        assert "node_modules" not in service_names
        assert ".git" not in service_names


def test_scan_empty_directory(db, registry):
    """Scanning an empty directory should return an empty result."""
    with tempfile.TemporaryDirectory() as tmpdir:
        scanner = Scanner(registry, db)
        result = scanner.scan(tmpdir)

        assert result.services == []
        assert result.endpoints == []
        assert result.calls == []
        assert result.edges == []


def test_collect_source_files_filters_correctly():
    """_collect_source_files should find source files and skip excluded dirs."""
    with tempfile.TemporaryDirectory() as tmpdir:
        os.makedirs(os.path.join(tmpdir, "src"))
        with open(os.path.join(tmpdir, "src", "main.py"), "w") as f:
            f.write("pass\n")
        with open(os.path.join(tmpdir, "src", "readme.txt"), "w") as f:
            f.write("not source\n")

        os.makedirs(os.path.join(tmpdir, "__pycache__"))
        with open(os.path.join(tmpdir, "__pycache__", "cached.py"), "w") as f:
            f.write("pass\n")

        files = _collect_source_files(tmpdir, ["__pycache__"])
        basenames = [os.path.basename(f) for f in files]
        assert "main.py" in basenames
        assert "readme.txt" not in basenames
        assert "cached.py" not in basenames


def test_detect_language_by_extension():
    """_detect_language should return the most common language by extension."""
    with tempfile.TemporaryDirectory() as tmpdir:
        for name in ["a.py", "b.py", "c.go"]:
            with open(os.path.join(tmpdir, name), "w") as f:
                f.write("pass\n")

        files = [os.path.join(tmpdir, n) for n in ["a.py", "b.py", "c.go"]]
        lang = _detect_language(files)
        assert lang is Language.PYTHON


def test_detect_framework_flask():
    """_detect_framework should detect Flask from import statements."""
    with tempfile.TemporaryDirectory() as tmpdir:
        filepath = os.path.join(tmpdir, "app.py")
        with open(filepath, "w") as f:
            f.write("from flask import Flask\n")

        framework = _detect_framework(Language.PYTHON, [filepath])
        assert framework is Framework.FLASK


def test_scan_directory_without_framework(db, registry):
    """A service directory with source files but no recognized framework is skipped."""
    with tempfile.TemporaryDirectory() as tmpdir:
        svc_dir = os.path.join(tmpdir, "plain-service")
        os.makedirs(svc_dir)
        with open(os.path.join(svc_dir, "main.py"), "w") as f:
            f.write("print('hello')\n")

        scanner = Scanner(registry, db)
        result = scanner.scan(tmpdir)
        assert result.services == []


def test_excludes_pb2_grpc_files():
    """
    _collect_source_files should exclude generated protobuf/gRPC files
    (*_pb2.py, *_pb2_grpc.py, *.pb.go, *_grpc.pb.go) while keeping
    real source files.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        real_files = ["server.py", "main.go", "handler.py"]
        generated_files = [
            "demo_pb2.py",
            "demo_pb2_grpc.py",
            "service.pb.go",
            "service_grpc.pb.go",
        ]

        for name in real_files + generated_files:
            with open(os.path.join(tmpdir, name), "w") as f:
                f.write("pass\n")

        collected = _collect_source_files(tmpdir, [])
        basenames = {os.path.basename(f) for f in collected}

        for real in real_files:
            assert real in basenames

        for gen in generated_files:
            assert gen not in basenames


def test_excludes_genproto_directory():
    """
    _collect_source_files should skip directories named genproto, generated,
    gen, build, and dist when they appear in the exclude list.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        os.makedirs(os.path.join(tmpdir, "src"))
        with open(os.path.join(tmpdir, "src", "main.py"), "w") as f:
            f.write("pass\n")

        for dirname in ["genproto", "generated", "gen"]:
            dirpath = os.path.join(tmpdir, dirname)
            os.makedirs(dirpath)
            with open(os.path.join(dirpath, "service.py"), "w") as f:
                f.write("pass\n")

        from crosslink.scanner import _DEFAULT_EXCLUDES

        collected = _collect_source_files(tmpdir, _DEFAULT_EXCLUDES)
        basenames = {os.path.basename(f) for f in collected}

        assert "main.py" in basenames

        collected_dirs = {os.path.basename(os.path.dirname(f)) for f in collected}
        assert "genproto" not in collected_dirs
        assert "generated" not in collected_dirs
        assert "gen" not in collected_dirs
