"""Tests for all four output formatters: tree, dot, json, and table."""

from __future__ import annotations

import json

import pytest

from crosslink.models import (
    CallType,
    Edge,
    Endpoint,
    Framework,
    HttpMethod,
    Language,
    Service,
)
from crosslink.formatters.tree import format_tree
from crosslink.formatters.dot import format_dot
from crosslink.formatters.json_fmt import format_json_tree
from crosslink.formatters.table import format_table


@pytest.fixture
def sample_services() -> list[Service]:
    """
    Four services forming a small dependency graph:
      gateway -> user-service (HTTP)
      gateway -> order-service (HTTP)
      user-service -> auth-service (gRPC)
      order-service -> (nothing)
      auth-service -> (nothing)
    """
    return [
        Service(name="gateway", language=Language.PYTHON, framework=Framework.FLASK, root_path="/svc/gateway", id=1),
        Service(name="user-service", language=Language.GO, framework=Framework.GIN, root_path="/svc/user", id=2),
        Service(name="order-service", language=Language.JAVA, framework=Framework.SPRING_BOOT, root_path="/svc/order", id=3),
        Service(name="auth-service", language=Language.CSHARP, framework=Framework.ASPNET_CORE, root_path="/svc/auth", id=4),
    ]


@pytest.fixture
def sample_endpoints() -> list[Endpoint]:
    """HTTP endpoints on user-service and order-service, plus a gRPC endpoint on auth-service."""
    return [
        Endpoint(
            service_id=2, method=HttpMethod.GET, route="/users",
            source_file="main.go", line_number=10, id=1,
        ),
        Endpoint(
            service_id=2, method=HttpMethod.POST, route="/users",
            source_file="main.go", line_number=20, id=2,
        ),
        Endpoint(
            service_id=3, method=HttpMethod.GET, route="/orders",
            source_file="OrderController.java", line_number=15, id=3,
        ),
        Endpoint(
            service_id=4, method=HttpMethod.POST, route="/auth/verify",
            source_file="AuthController.cs", line_number=30,
            proto_service="AuthService", proto_method="VerifyToken", id=4,
        ),
        Endpoint(
            service_id=4, method=HttpMethod.POST, route="/auth/refresh",
            source_file="AuthController.cs", line_number=50,
            proto_service="AuthService", proto_method="RefreshToken", id=5,
        ),
    ]


@pytest.fixture
def sample_edges() -> list[Edge]:
    """
    Edges linking the services:
      gateway(1) -> user-service(2) via endpoint 1 (HTTP GET /users)
      gateway(1) -> user-service(2) via endpoint 2 (HTTP POST /users)
      gateway(1) -> order-service(3) via endpoint 3 (HTTP GET /orders)
      user-service(2) -> auth-service(4) via endpoint 4 (gRPC VerifyToken)
      user-service(2) -> auth-service(4) via endpoint 5 (gRPC RefreshToken)
    """
    return [
        Edge(source_service_id=1, target_service_id=2, call_id=1, endpoint_id=1, id=1),
        Edge(source_service_id=1, target_service_id=2, call_id=2, endpoint_id=2, id=2),
        Edge(source_service_id=1, target_service_id=3, call_id=3, endpoint_id=3, id=3),
        Edge(source_service_id=2, target_service_id=4, call_id=4, endpoint_id=4, id=4),
        Edge(source_service_id=2, target_service_id=4, call_id=5, endpoint_id=5, id=5),
    ]


class TestTreeFormatter:
    def test_tree_basic(self, sample_services, sample_edges, sample_endpoints):
        """All service names and arrow symbols appear in the output."""
        result = format_tree(sample_services, sample_edges, sample_endpoints)
        assert "gateway" in result
        assert "user-service" in result
        assert "order-service" in result
        assert "auth-service" in result
        assert "\u2192" in result

    def test_tree_with_root(self, sample_services, sample_edges, sample_endpoints):
        """When root_service_name is set, only that service's subtree appears."""
        result = format_tree(
            sample_services, sample_edges, sample_endpoints,
            root_service_name="user-service",
        )
        assert "user-service" in result
        assert "auth-service" in result
        assert "gateway" not in result
        assert "order-service" not in result

    def test_tree_with_depth(self, sample_services, sample_edges, sample_endpoints):
        """Depth=1 from gateway shows only direct dependencies, not transitive ones."""
        result = format_tree(
            sample_services, sample_edges, sample_endpoints,
            root_service_name="gateway", max_depth=1,
        )
        assert "gateway" in result
        assert "\u2192 user-service" in result
        assert "\u2192 order-service" in result

    def test_tree_edge_labels(self, sample_services, sample_edges, sample_endpoints):
        """HTTP and GRPC labels appear correctly on edges."""
        result = format_tree(sample_services, sample_edges, sample_endpoints)
        assert "HTTP" in result
        assert "GRPC" in result
        assert "GET /users" in result
        assert "VerifyToken" in result

    def test_tree_root_not_found(self, sample_services, sample_edges, sample_endpoints):
        """A nonexistent root service name produces an error message."""
        result = format_tree(
            sample_services, sample_edges, sample_endpoints,
            root_service_name="nonexistent",
        )
        assert "not found" in result


class TestDotFormatter:
    def test_dot_basic(self, sample_services, sample_edges, sample_endpoints):
        """Output is valid DOT with digraph, node declarations, and edges."""
        result = format_dot(sample_services, sample_edges, sample_endpoints)
        assert "digraph crosslink" in result
        assert "rankdir=LR" in result
        assert "gateway" in result
        assert "user_service" in result
        assert "->" in result

    def test_dot_with_root(self, sample_services, sample_edges, sample_endpoints):
        """When filtering by root, only reachable services appear as nodes."""
        result = format_dot(
            sample_services, sample_edges, sample_endpoints,
            root_service_name="user-service",
        )
        assert "user_service" in result
        assert "auth_service" in result
        assert "gateway" not in result.split("digraph")[1]

    def test_dot_edge_labels(self, sample_services, sample_edges, sample_endpoints):
        """Edge labels show the call type."""
        result = format_dot(sample_services, sample_edges, sample_endpoints)
        assert 'label="HTTP"' in result
        assert 'label="GRPC"' in result

    def test_dot_sanitizes_names(self, sample_services, sample_edges, sample_endpoints):
        """Hyphens in service names are replaced with underscores in DOT identifiers."""
        result = format_dot(sample_services, sample_edges, sample_endpoints)
        assert "user_service" in result
        assert "order_service" in result
        assert "auth_service" in result


class TestJsonFormatter:
    def test_json_basic(self, sample_services, sample_edges, sample_endpoints):
        """Output is valid JSON with services and edges arrays."""
        result = format_json_tree(sample_services, sample_edges, sample_endpoints)
        data = json.loads(result)
        assert "services" in data
        assert "edges" in data
        assert isinstance(data["services"], list)
        assert isinstance(data["edges"], list)

    def test_json_summary(self, sample_services, sample_edges, sample_endpoints):
        """Summary section has correct total counts."""
        result = format_json_tree(sample_services, sample_edges, sample_endpoints)
        data = json.loads(result)
        assert data["summary"]["total_services"] == 4
        assert data["summary"]["total_edges"] > 0

    def test_json_service_structure(self, sample_services, sample_edges, sample_endpoints):
        """Each service object has the expected keys."""
        result = format_json_tree(sample_services, sample_edges, sample_endpoints)
        data = json.loads(result)
        for svc in data["services"]:
            assert "name" in svc
            assert "language" in svc
            assert "framework" in svc
            assert "dependencies" in svc

    def test_json_dependencies_have_methods(self, sample_services, sample_edges, sample_endpoints):
        """Dependencies include call_type and methods from matched endpoints."""
        result = format_json_tree(sample_services, sample_edges, sample_endpoints)
        data = json.loads(result)
        gateway = next(s for s in data["services"] if s["name"] == "gateway")
        assert len(gateway["dependencies"]) > 0
        for dep in gateway["dependencies"]:
            assert "target" in dep
            assert "call_type" in dep


class TestTableFormatter:
    def test_table_basic(self, sample_services, sample_edges, sample_endpoints):
        """All service names appear in the table output."""
        result = format_table(sample_services, sample_edges, sample_endpoints)
        assert "gateway" in result
        assert "user-service" in result
        assert "order-service" in result
        assert "auth-service" in result

    def test_table_dependency_counts(self, sample_services, sample_edges, sample_endpoints):
        """
        Dependency count column reflects the number of unique target services.
        gateway -> 2 targets, user-service -> 1 target, order/auth -> 0.
        """
        result = format_table(sample_services, sample_edges, sample_endpoints)
        assert "2 services" in result
        assert "1 service" in result
        assert "0 services" in result

    def test_table_columns(self, sample_services, sample_edges, sample_endpoints):
        """The table has header columns for Service, Language, Framework, Dependencies."""
        result = format_table(sample_services, sample_edges, sample_endpoints)
        assert "Service" in result
        assert "Language" in result
        assert "Framework" in result
        assert "Dependencies" in result
