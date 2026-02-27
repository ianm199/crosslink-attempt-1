"""Directory scanner that discovers services and dispatches extractors."""

from __future__ import annotations

import os
from collections import Counter
from urllib.parse import urlparse

from crosslink.db import Database
from crosslink.extractors.registry import ExtractorRegistry
from crosslink.models import (
    Call,
    Endpoint,
    Framework,
    Language,
    ScanResult,
    Service,
)
from crosslink.parsing import ParserPool
from crosslink.proto_parser import find_and_parse_protos

_DEFAULT_EXCLUDES = [
    ".git",
    "node_modules",
    "vendor",
    "__pycache__",
    ".venv",
    "target",
    "bin",
    "obj",
    "genproto",
    "generated",
    "gen",
    "build",
    "dist",
]

_GENERATED_FILE_SUFFIXES = (
    "_pb2.py",
    "_pb2_grpc.py",
    ".pb.go",
    "_grpc.pb.go",
)

_EXTENSION_TO_LANGUAGE: dict[str, Language] = {
    ".py": Language.PYTHON,
    ".go": Language.GO,
    ".java": Language.JAVA,
    ".cs": Language.CSHARP,
    ".js": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TYPESCRIPT,
}

_FRAMEWORK_PATTERNS: dict[Language, list[tuple[str, Framework]]] = {
    Language.PYTHON: [
        ("from fastapi", Framework.FASTAPI),
        ("import fastapi", Framework.FASTAPI),
        ("from flask", Framework.FLASK),
        ("import flask", Framework.FLASK),
        ("from django", Framework.DJANGO),
        ("_pb2_grpc", Framework.GRPC),
    ],
    Language.GO: [
        ('"github.com/gin-gonic/gin"', Framework.GIN),
        ('"github.com/gorilla/mux"', Framework.GORILLA_MUX),
        ('"net/http"', Framework.NET_HTTP),
        ('"google.golang.org/grpc"', Framework.GRPC),
    ],
    Language.JAVA: [
        ("springframework", Framework.SPRING_BOOT),
        ("io.grpc", Framework.GRPC),
    ],
    Language.CSHARP: [
        ("Microsoft.AspNetCore", Framework.ASPNET_CORE),
        ("Grpc.Core", Framework.GRPC),
        ("Grpc.Net", Framework.GRPC),
    ],
    Language.JAVASCRIPT: [
        ("express", Framework.EXPRESS),
        ("fastify", Framework.FASTIFY),
        ("@nestjs", Framework.NESTJS),
        ("@grpc", Framework.GRPC),
    ],
    Language.TYPESCRIPT: [
        ("express", Framework.EXPRESS),
        ("fastify", Framework.FASTIFY),
        ("@nestjs", Framework.NESTJS),
        ("@grpc", Framework.GRPC),
    ],
}


def _is_generated_file(filename: str) -> bool:
    """
    Return True if the filename matches a known generated protobuf/gRPC
    file pattern that should be excluded from scanning.
    """
    for suffix in _GENERATED_FILE_SUFFIXES:
        if filename.endswith(suffix):
            return True
    return False


def _collect_source_files(directory: str, exclude: list[str]) -> list[str]:
    """
    Recursively collect all source files from a directory,
    skipping subdirectories whose names appear in the exclude list
    and filtering out generated protobuf/gRPC stub files.
    """
    source_files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(directory):
        dirnames[:] = [d for d in dirnames if d not in exclude]
        for filename in filenames:
            if _is_generated_file(filename):
                continue
            ext = os.path.splitext(filename)[1]
            if ext in _EXTENSION_TO_LANGUAGE:
                source_files.append(os.path.join(dirpath, filename))
    return source_files


def _detect_language(source_files: list[str]) -> Language | None:
    """
    Determine the primary language of a service directory
    by counting file extensions.
    """
    counter: Counter[Language] = Counter()
    for filepath in source_files:
        ext = os.path.splitext(filepath)[1]
        lang = _EXTENSION_TO_LANGUAGE.get(ext)
        if lang is not None:
            counter[lang] += 1
    if not counter:
        return None
    return counter.most_common(1)[0][0]


def _detect_framework(language: Language, source_files: list[str]) -> Framework | None:
    """
    Detect the framework used by reading source files and checking
    for known import patterns.

    Reads up to 10 files and checks each line against the patterns
    registered for the given language.
    """
    patterns = _FRAMEWORK_PATTERNS.get(language, [])
    if not patterns:
        return None
    files_to_check = source_files[:10]
    for filepath in files_to_check:
        try:
            with open(filepath, "r", errors="replace") as f:
                content = f.read()
        except OSError:
            continue
        for pattern, framework in patterns:
            if pattern in content:
                return framework
    return None


class Scanner:
    """
    Walks a directory tree, discovers microservices, and extracts
    endpoints and calls from source files.
    """

    def __init__(self, registry: ExtractorRegistry, db: Database) -> None:
        self._registry = registry
        self._db = db
        self._pool = ParserPool()

    def scan(
        self,
        root_path: str,
        exclude: list[str] | None = None,
        proto_dir: str | None = None,
    ) -> ScanResult:
        """
        Scan a directory tree for microservices.

        Walks each immediate subdirectory of root_path, detects services by
        language/framework, runs extractors to find endpoints and calls,
        and stores everything in the database.
        """
        exclude_list = exclude if exclude is not None else _DEFAULT_EXCLUDES
        result = ScanResult()

        proto_definitions = find_and_parse_protos(root_path, proto_dir)
        result.proto_definitions = proto_definitions

        entries = sorted(os.listdir(root_path))
        for entry in entries:
            entry_path = os.path.join(root_path, entry)
            if not os.path.isdir(entry_path):
                continue
            if entry in exclude_list:
                continue
            self._scan_service_directory(entry, entry_path, exclude_list, result)

        return result

    def _scan_service_directory(
        self,
        service_name: str,
        service_path: str,
        exclude: list[str],
        result: ScanResult,
    ) -> None:
        """
        Process a single service directory: detect language/framework,
        register the service, and extract endpoints and calls from its files.
        """
        source_files = _collect_source_files(service_path, exclude)
        if not source_files:
            return

        language = _detect_language(source_files)
        if language is None:
            return

        framework = _detect_framework(language, source_files)
        if framework is None:
            return

        service = Service(
            name=service_name,
            language=language,
            framework=framework,
            root_path=service_path,
        )
        service = self._db.insert_service(service)
        result.services.append(service)

        server_extractors = self._registry.get_server_extractors(language)
        client_extractors = self._registry.get_client_extractors(language)

        for filepath in source_files:
            try:
                with open(filepath, "rb") as f:
                    source_code = f.read()
            except OSError:
                continue

            for extractor in server_extractors:
                endpoints = extractor.extract_endpoints(source_code, filepath)
                for ep in endpoints:
                    ep.service_id = service.id
                    ep = self._db.insert_endpoint(ep)
                    result.endpoints.append(ep)

            for extractor in client_extractors:
                calls = extractor.extract_calls(source_code, filepath)
                for call in calls:
                    call.service_id = service.id
                    call = self._db.insert_call(call)
                    result.calls.append(call)
