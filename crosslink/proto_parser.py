"""Parses .proto files to extract gRPC service and method definitions."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field


@dataclass
class ProtoMethod:
    """A single RPC method within a gRPC service definition."""

    name: str
    input_type: str
    output_type: str


@dataclass
class ProtoService:
    """A gRPC service definition extracted from a .proto file."""

    name: str
    package: str
    methods: list[ProtoMethod]
    file_path: str


@dataclass
class ProtoDefinitions:
    """All service definitions found across all .proto files in a directory."""

    services: list[ProtoService] = field(default_factory=list)


PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)

SERVICE_HEAD_RE = re.compile(r"service\s+(\w+)\s*\{")

RPC_RE = re.compile(
    r"rpc\s+(\w+)\s*\(\s*(?:stream\s+)?([\w.]+)\s*\)"
    r"\s+returns\s*\(\s*(?:stream\s+)?([\w.]+)\s*\)"
)


def _extract_service_blocks(content: str) -> list[tuple[str, str]]:
    """
    Find all top-level service blocks by matching braces.
    Returns a list of (service_name, service_body) tuples.
    """
    blocks: list[tuple[str, str]] = []
    for head_match in SERVICE_HEAD_RE.finditer(content):
        service_name = head_match.group(1)
        brace_start = head_match.end() - 1
        depth = 0
        for i in range(brace_start, len(content)):
            if content[i] == "{":
                depth += 1
            elif content[i] == "}":
                depth -= 1
                if depth == 0:
                    body = content[brace_start + 1 : i]
                    blocks.append((service_name, body))
                    break
    return blocks


def _strip_comments(text: str) -> str:
    """Remove single-line (//) and block (/* */) comments from proto source."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def parse_proto_file(file_path: str) -> list[ProtoService]:
    """
    Parse a single .proto file and extract all service definitions.

    Handles:
    - package declaration
    - service blocks with rpc methods
    - Nested message types in rpc signatures (e.g., google.protobuf.Empty)
    - Comments (skip lines starting with // and block comments)
    - Multi-line service definitions
    - stream keyword in rpc signatures (stripped from types)
    """
    with open(file_path) as f:
        raw = f.read()

    content = _strip_comments(raw)

    package_match = PACKAGE_RE.search(content)
    package = package_match.group(1) if package_match else ""

    services: list[ProtoService] = []
    for service_name, service_body in _extract_service_blocks(content):

        methods: list[ProtoMethod] = []
        for rpc_match in RPC_RE.finditer(service_body):
            methods.append(
                ProtoMethod(
                    name=rpc_match.group(1),
                    input_type=rpc_match.group(2),
                    output_type=rpc_match.group(3),
                )
            )

        services.append(
            ProtoService(
                name=service_name,
                package=package,
                methods=methods,
                file_path=file_path,
            )
        )

    return services


def find_and_parse_protos(
    root_path: str, proto_dir: str | None = None
) -> ProtoDefinitions:
    """
    Recursively find all .proto files under root_path (or proto_dir if specified)
    and parse them all.
    """
    search_root = proto_dir if proto_dir is not None else root_path
    definitions = ProtoDefinitions()

    for dirpath, _dirnames, filenames in os.walk(search_root):
        for filename in filenames:
            if filename.endswith(".proto"):
                full_path = os.path.join(dirpath, filename)
                definitions.services.extend(parse_proto_file(full_path))

    return definitions


def lookup_service_method(
    definitions: ProtoDefinitions, service_name: str, method_name: str
) -> ProtoService | None:
    """
    Find which ProtoService defines a given service+method combination.
    Used by the resolver to match gRPC calls to service implementations.
    """
    for service in definitions.services:
        if service.name != service_name:
            continue
        for method in service.methods:
            if method.name == method_name:
                return service
    return None
