from __future__ import annotations

import enum
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from crosslink.proto_parser import ProtoDefinitions


class Language(enum.Enum):
    PYTHON = "python"
    GO = "go"
    JAVA = "java"
    CSHARP = "csharp"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"


class Framework(enum.Enum):
    FASTAPI = "fastapi"
    FLASK = "flask"
    DJANGO = "django"
    GIN = "gin"
    GORILLA_MUX = "gorilla_mux"
    NET_HTTP = "net_http"
    SPRING_BOOT = "spring_boot"
    ASPNET_CORE = "aspnet_core"
    EXPRESS = "express"
    FASTIFY = "fastify"
    NESTJS = "nestjs"
    GRPC = "grpc"


class CallType(enum.Enum):
    HTTP = "http"
    GRPC = "grpc"


class HttpMethod(enum.Enum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"
    PATCH = "PATCH"
    HEAD = "HEAD"
    OPTIONS = "OPTIONS"
    ANY = "ANY"


@dataclass
class Service:
    name: str
    language: Language
    framework: Framework
    root_path: str
    id: int | None = None


@dataclass
class Endpoint:
    service_id: int
    method: HttpMethod
    route: str
    source_file: str
    line_number: int
    proto_service: str | None = None
    proto_method: str | None = None
    id: int | None = None


@dataclass
class Call:
    service_id: int
    target: str
    source_file: str
    line_number: int
    call_type: CallType
    http_method: HttpMethod | None = None
    proto_service: str | None = None
    proto_method: str | None = None
    id: int | None = None


@dataclass
class Edge:
    source_service_id: int
    target_service_id: int
    call_id: int
    endpoint_id: int | None = None
    id: int | None = None


@dataclass
class ScanResult:
    services: list[Service] = field(default_factory=list)
    endpoints: list[Endpoint] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)
    proto_definitions: ProtoDefinitions | None = None
