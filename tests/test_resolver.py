"""Tests for the resolver that matches calls to endpoints."""

from __future__ import annotations

import pytest

from crosslink.db import Database
from crosslink.models import (
    Call,
    CallType,
    Edge,
    Endpoint,
    Framework,
    HttpMethod,
    Language,
    Service,
)
from crosslink.proto_parser import ProtoDefinitions, ProtoMethod, ProtoService
from crosslink.resolver import (
    Resolver,
    _match_grpc_service_name,
    _normalize_service_name,
    _parse_http_target,
)


@pytest.fixture
def db():
    """Provide a fresh in-memory database for each test."""
    database = Database(":memory:")
    yield database
    database.close()


def _insert_service(db: Database, name: str, language: Language, framework: Framework) -> Service:
    """Helper to insert a service and return it with its id set."""
    return db.insert_service(
        Service(name=name, language=language, framework=framework, root_path=f"/services/{name}")
    )


def test_resolve_http_call(db):
    """An HTTP call whose URL hostname matches a service name should produce an edge."""
    gateway = _insert_service(db, "gateway", Language.PYTHON, Framework.FLASK)
    user_svc = _insert_service(db, "user-service", Language.GO, Framework.GIN)

    endpoint = db.insert_endpoint(
        Endpoint(
            service_id=user_svc.id,
            method=HttpMethod.GET,
            route="/users",
            source_file="main.go",
            line_number=10,
        )
    )

    call = db.insert_call(
        Call(
            service_id=gateway.id,
            target="http://user-service:8080/users",
            source_file="app.py",
            line_number=5,
            call_type=CallType.HTTP,
            http_method=HttpMethod.GET,
        )
    )

    resolver = Resolver(db)
    edges = resolver.resolve()

    assert len(edges) == 1
    assert edges[0].source_service_id == gateway.id
    assert edges[0].target_service_id == user_svc.id
    assert edges[0].call_id == call.id
    assert edges[0].endpoint_id == endpoint.id


def test_resolve_hostname_matching(db):
    """
    A URL like 'http://user-service:8080/users' should match a service
    named 'user-service', stripping the port from the hostname.
    """
    user_svc = _insert_service(db, "user-service", Language.GO, Framework.GIN)
    gateway = _insert_service(db, "gateway", Language.PYTHON, Framework.FLASK)

    db.insert_endpoint(
        Endpoint(
            service_id=user_svc.id,
            method=HttpMethod.GET,
            route="/users",
            source_file="main.go",
            line_number=10,
        )
    )

    db.insert_call(
        Call(
            service_id=gateway.id,
            target="http://user-service:8080/users",
            source_file="app.py",
            line_number=5,
            call_type=CallType.HTTP,
            http_method=HttpMethod.GET,
        )
    )

    resolver = Resolver(db)
    edges = resolver.resolve()

    assert len(edges) == 1
    assert edges[0].target_service_id == user_svc.id


def test_resolve_no_match(db):
    """A call to an unknown service should produce no edges."""
    gateway = _insert_service(db, "gateway", Language.PYTHON, Framework.FLASK)

    db.insert_call(
        Call(
            service_id=gateway.id,
            target="http://unknown-service:9999/data",
            source_file="app.py",
            line_number=5,
            call_type=CallType.HTTP,
            http_method=HttpMethod.GET,
        )
    )

    resolver = Resolver(db)
    edges = resolver.resolve()

    assert len(edges) == 0


def test_resolve_grpc_call(db):
    """A gRPC call should resolve to the endpoint with matching proto_service and proto_method."""
    client_svc = _insert_service(db, "api-gateway", Language.PYTHON, Framework.GRPC)
    grpc_svc = _insert_service(db, "user-service", Language.PYTHON, Framework.GRPC)

    endpoint = db.insert_endpoint(
        Endpoint(
            service_id=grpc_svc.id,
            method=HttpMethod.ANY,
            route="/grpc/UserService/GetUser",
            source_file="user_servicer.py",
            line_number=10,
            proto_service="UserService",
            proto_method="GetUser",
        )
    )

    call = db.insert_call(
        Call(
            service_id=client_svc.id,
            target="UserService.GetUser",
            source_file="client.py",
            line_number=5,
            call_type=CallType.GRPC,
            proto_service="UserService",
            proto_method="GetUser",
        )
    )

    resolver = Resolver(db)
    edges = resolver.resolve()

    assert len(edges) == 1
    assert edges[0].source_service_id == client_svc.id
    assert edges[0].target_service_id == grpc_svc.id
    assert edges[0].call_id == call.id
    assert edges[0].endpoint_id == endpoint.id


def test_resolve_multiple_edges(db):
    """Multiple calls from one service to another should each produce an edge."""
    gateway = _insert_service(db, "gateway", Language.PYTHON, Framework.FLASK)
    user_svc = _insert_service(db, "user-service", Language.GO, Framework.GIN)

    ep_users = db.insert_endpoint(
        Endpoint(
            service_id=user_svc.id,
            method=HttpMethod.GET,
            route="/users",
            source_file="main.go",
            line_number=10,
        )
    )

    ep_profile = db.insert_endpoint(
        Endpoint(
            service_id=user_svc.id,
            method=HttpMethod.GET,
            route="/profile",
            source_file="main.go",
            line_number=20,
        )
    )

    call_users = db.insert_call(
        Call(
            service_id=gateway.id,
            target="http://user-service:8080/users",
            source_file="app.py",
            line_number=5,
            call_type=CallType.HTTP,
            http_method=HttpMethod.GET,
        )
    )

    call_profile = db.insert_call(
        Call(
            service_id=gateway.id,
            target="http://user-service:8080/profile",
            source_file="app.py",
            line_number=10,
            call_type=CallType.HTTP,
            http_method=HttpMethod.GET,
        )
    )

    resolver = Resolver(db)
    edges = resolver.resolve()

    assert len(edges) == 2

    edge_call_ids = {e.call_id for e in edges}
    assert call_users.id in edge_call_ids
    assert call_profile.id in edge_call_ids

    for edge in edges:
        assert edge.source_service_id == gateway.id
        assert edge.target_service_id == user_svc.id


def test_normalize_service_name():
    """Hyphens and underscores should be treated equivalently."""
    assert _normalize_service_name("user-service") == _normalize_service_name("user_service")
    assert _normalize_service_name("User-Service") == _normalize_service_name("user_service")
    assert _normalize_service_name("My-Cool-API") == "my_cool_api"


def test_resolve_hyphen_underscore_match(db):
    """A call to 'user-service' should match a service named 'user_service'."""
    gateway = _insert_service(db, "gateway", Language.PYTHON, Framework.FLASK)
    user_svc = _insert_service(db, "user_service", Language.GO, Framework.GIN)

    db.insert_endpoint(
        Endpoint(
            service_id=user_svc.id,
            method=HttpMethod.GET,
            route="/users",
            source_file="main.go",
            line_number=10,
        )
    )

    db.insert_call(
        Call(
            service_id=gateway.id,
            target="http://user-service:8080/users",
            source_file="app.py",
            line_number=5,
            call_type=CallType.HTTP,
            http_method=HttpMethod.GET,
        )
    )

    resolver = Resolver(db)
    edges = resolver.resolve()

    assert len(edges) == 1
    assert edges[0].target_service_id == user_svc.id


def test_parse_http_target_with_port():
    """_parse_http_target should strip the port from the hostname."""
    hostname, path = _parse_http_target("http://user-service:8080/users")
    assert hostname == "user-service"
    assert path == "/users"


def test_parse_http_target_without_scheme():
    """_parse_http_target should handle URLs without a scheme."""
    hostname, path = _parse_http_target("user-service:8080/users")
    assert hostname == "user-service"
    assert path == "/users"


def test_parse_http_target_trailing_slash():
    """_parse_http_target should normalize trailing slashes."""
    hostname, path = _parse_http_target("http://svc:80/api/")
    assert hostname == "svc"
    assert path == "/api"


def test_parse_http_target_root_path():
    """_parse_http_target should return '/' for URLs with no path."""
    hostname, path = _parse_http_target("http://svc:80")
    assert hostname == "svc"
    assert path == "/"


def test_resolve_call_without_matching_endpoint(db):
    """
    A call to a known service but with no matching endpoint should still
    produce an edge, but with endpoint_id set to None.
    """
    gateway = _insert_service(db, "gateway", Language.PYTHON, Framework.FLASK)
    user_svc = _insert_service(db, "user-service", Language.GO, Framework.GIN)

    db.insert_endpoint(
        Endpoint(
            service_id=user_svc.id,
            method=HttpMethod.GET,
            route="/users",
            source_file="main.go",
            line_number=10,
        )
    )

    db.insert_call(
        Call(
            service_id=gateway.id,
            target="http://user-service:8080/nonexistent",
            source_file="app.py",
            line_number=5,
            call_type=CallType.HTTP,
            http_method=HttpMethod.GET,
        )
    )

    resolver = Resolver(db)
    edges = resolver.resolve()

    assert len(edges) == 1
    assert edges[0].endpoint_id is None
    assert edges[0].target_service_id == user_svc.id


def test_grpc_name_matching():
    """
    _match_grpc_service_name should match a proto service name like
    ProductCatalogService to a directory-based service named productcatalogservice.
    """
    svc = Service(
        name="productcatalogservice",
        language=Language.GO,
        framework=Framework.GRPC,
        root_path="/services/productcatalogservice",
        id=1,
    )
    lookup = {"productcatalogservice": svc}

    result = _match_grpc_service_name("ProductCatalogService", lookup)
    assert result is svc


def test_grpc_name_matching_without_suffix():
    """
    _match_grpc_service_name should match AdService to a directory named
    adservice by first trying the direct lowercase form.
    """
    svc = Service(
        name="adservice",
        language=Language.JAVA,
        framework=Framework.GRPC,
        root_path="/services/adservice",
        id=1,
    )
    lookup = {"adservice": svc}

    result = _match_grpc_service_name("AdService", lookup)
    assert result is svc


def test_grpc_name_matching_stem_only():
    """
    _match_grpc_service_name should match CartService to a directory named
    cart by stripping the Service suffix when the full name doesn't match.
    """
    svc = Service(
        name="cart",
        language=Language.GO,
        framework=Framework.GRPC,
        root_path="/services/cart",
        id=1,
    )
    lookup = {"cart": svc}

    result = _match_grpc_service_name("CartService", lookup)
    assert result is svc


def test_grpc_name_matching_add_suffix():
    """
    _match_grpc_service_name should match a proto service name without
    a Service suffix by appending 'service' to try the lookup.
    """
    svc = Service(
        name="emailservice",
        language=Language.PYTHON,
        framework=Framework.GRPC,
        root_path="/services/emailservice",
        id=1,
    )
    lookup = {"emailservice": svc}

    result = _match_grpc_service_name("Email", lookup)
    assert result is svc


def test_grpc_resolution_with_name_matching(db):
    """
    A gRPC call with proto_service=ProductCatalogService should resolve to
    a service named productcatalogservice even when no endpoint has matching
    proto metadata, using the name-based matching strategy.
    """
    frontend = _insert_service(db, "frontend", Language.GO, Framework.GRPC)
    catalog = _insert_service(db, "productcatalogservice", Language.GO, Framework.GRPC)

    call = db.insert_call(
        Call(
            service_id=frontend.id,
            target="ProductCatalogService.ListProducts",
            source_file="main.go",
            line_number=42,
            call_type=CallType.GRPC,
            proto_service="ProductCatalogService",
            proto_method="ListProducts",
        )
    )

    resolver = Resolver(db)
    edges = resolver.resolve()

    assert len(edges) == 1
    assert edges[0].source_service_id == frontend.id
    assert edges[0].target_service_id == catalog.id
    assert edges[0].call_id == call.id
    assert edges[0].endpoint_id is None
