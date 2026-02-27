"""Tests for the crosslink SQLite storage layer."""

from __future__ import annotations

import pathlib
import sqlite3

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


@pytest.fixture
def db(tmp_path: pathlib.Path) -> Database:
    """Provide a fresh Database backed by a temporary file."""
    return Database(str(tmp_path / "test.db"))


def _make_service(name: str = "gateway") -> Service:
    return Service(
        name=name,
        language=Language.PYTHON,
        framework=Framework.FASTAPI,
        root_path="/repo/gateway",
    )


def _make_endpoint(service_id: int) -> Endpoint:
    return Endpoint(
        service_id=service_id,
        method=HttpMethod.GET,
        route="/health",
        source_file="app.py",
        line_number=10,
    )


def _make_call(service_id: int) -> Call:
    return Call(
        service_id=service_id,
        target="http://users-service/api/users",
        source_file="client.py",
        line_number=25,
        call_type=CallType.HTTP,
        http_method=HttpMethod.POST,
    )


def _make_grpc_call(service_id: int) -> Call:
    return Call(
        service_id=service_id,
        target="users-service:50051",
        source_file="grpc_client.py",
        line_number=40,
        call_type=CallType.GRPC,
        proto_service="UserService",
        proto_method="GetUser",
    )


class TestCreateTables:
    def test_create_tables(self, db: Database) -> None:
        """All four tables should exist after initialization."""
        conn = db._conn
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        table_names = [row[0] for row in rows]
        assert "services" in table_names
        assert "endpoints" in table_names
        assert "calls" in table_names
        assert "edges" in table_names

    def test_wal_mode_enabled(self, db: Database) -> None:
        """WAL journal mode should be active."""
        mode = db._conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode == "wal"

    def test_foreign_keys_enabled(self, db: Database) -> None:
        """Foreign key enforcement should be on."""
        fk = db._conn.execute("PRAGMA foreign_keys").fetchone()[0]
        assert fk == 1


class TestInsertAndGetService:
    def test_insert_and_get_service(self, db: Database) -> None:
        """Inserted service should round-trip through the database."""
        svc = _make_service()
        returned = db.insert_service(svc)
        assert returned.id is not None
        assert returned.id >= 1

        all_svcs = db.get_all_services()
        assert len(all_svcs) == 1
        assert all_svcs[0].name == "gateway"
        assert all_svcs[0].language == Language.PYTHON
        assert all_svcs[0].framework == Framework.FASTAPI
        assert all_svcs[0].root_path == "/repo/gateway"
        assert all_svcs[0].id == returned.id

    def test_insert_multiple_services(self, db: Database) -> None:
        """Multiple services with distinct names should all persist."""
        db.insert_service(_make_service("alpha"))
        db.insert_service(_make_service("beta"))
        db.insert_service(_make_service("gamma"))
        assert len(db.get_all_services()) == 3

    def test_insert_duplicate_name_raises(self, db: Database) -> None:
        """Inserting a service with a duplicate name should raise."""
        db.insert_service(_make_service("gateway"))
        with pytest.raises(sqlite3.IntegrityError):
            db.insert_service(_make_service("gateway"))


class TestInsertAndGetEndpoint:
    def test_insert_and_get_endpoint(self, db: Database) -> None:
        """Inserted endpoint should round-trip through the database."""
        svc = db.insert_service(_make_service())
        ep = _make_endpoint(svc.id)
        returned = db.insert_endpoint(ep)
        assert returned.id is not None

        all_eps = db.get_all_endpoints()
        assert len(all_eps) == 1
        assert all_eps[0].service_id == svc.id
        assert all_eps[0].method == HttpMethod.GET
        assert all_eps[0].route == "/health"
        assert all_eps[0].source_file == "app.py"
        assert all_eps[0].line_number == 10
        assert all_eps[0].proto_service is None
        assert all_eps[0].proto_method is None

    def test_insert_endpoint_with_proto_fields(self, db: Database) -> None:
        """Proto fields should persist when provided."""
        svc = db.insert_service(_make_service())
        ep = Endpoint(
            service_id=svc.id,
            method=HttpMethod.POST,
            route="/UserService/GetUser",
            source_file="service.py",
            line_number=5,
            proto_service="UserService",
            proto_method="GetUser",
        )
        db.insert_endpoint(ep)
        fetched = db.get_all_endpoints()[0]
        assert fetched.proto_service == "UserService"
        assert fetched.proto_method == "GetUser"


class TestInsertAndGetCall:
    def test_insert_and_get_http_call(self, db: Database) -> None:
        """HTTP call should round-trip with http_method preserved."""
        svc = db.insert_service(_make_service())
        call = _make_call(svc.id)
        returned = db.insert_call(call)
        assert returned.id is not None

        all_calls = db.get_all_calls()
        assert len(all_calls) == 1
        assert all_calls[0].service_id == svc.id
        assert all_calls[0].target == "http://users-service/api/users"
        assert all_calls[0].call_type == CallType.HTTP
        assert all_calls[0].http_method == HttpMethod.POST
        assert all_calls[0].proto_service is None
        assert all_calls[0].proto_method is None

    def test_insert_and_get_grpc_call(self, db: Database) -> None:
        """gRPC call should round-trip with proto fields preserved."""
        svc = db.insert_service(_make_service())
        call = _make_grpc_call(svc.id)
        returned = db.insert_call(call)
        assert returned.id is not None

        fetched = db.get_all_calls()[0]
        assert fetched.call_type == CallType.GRPC
        assert fetched.http_method is None
        assert fetched.proto_service == "UserService"
        assert fetched.proto_method == "GetUser"


class TestInsertAndGetEdge:
    def test_insert_and_get_edge(self, db: Database) -> None:
        """Edge should round-trip through the database."""
        svc_a = db.insert_service(_make_service("alpha"))
        svc_b = db.insert_service(_make_service("beta"))
        call = db.insert_call(_make_call(svc_a.id))
        ep = db.insert_endpoint(_make_endpoint(svc_b.id))

        edge = Edge(
            source_service_id=svc_a.id,
            target_service_id=svc_b.id,
            call_id=call.id,
            endpoint_id=ep.id,
        )
        returned = db.insert_edge(edge)
        assert returned.id is not None

        all_edges = db.get_all_edges()
        assert len(all_edges) == 1
        assert all_edges[0].source_service_id == svc_a.id
        assert all_edges[0].target_service_id == svc_b.id
        assert all_edges[0].call_id == call.id
        assert all_edges[0].endpoint_id == ep.id

    def test_insert_edge_without_endpoint(self, db: Database) -> None:
        """Edge with no matched endpoint should store endpoint_id as None."""
        svc_a = db.insert_service(_make_service("alpha"))
        svc_b = db.insert_service(_make_service("beta"))
        call = db.insert_call(_make_call(svc_a.id))

        edge = Edge(
            source_service_id=svc_a.id,
            target_service_id=svc_b.id,
            call_id=call.id,
        )
        db.insert_edge(edge)
        fetched = db.get_all_edges()[0]
        assert fetched.endpoint_id is None


class TestGetByService:
    def test_get_endpoints_by_service(self, db: Database) -> None:
        """Filtering endpoints by service_id should return only matching rows."""
        svc_a = db.insert_service(_make_service("alpha"))
        svc_b = db.insert_service(_make_service("beta"))
        db.insert_endpoint(_make_endpoint(svc_a.id))
        db.insert_endpoint(_make_endpoint(svc_a.id))
        db.insert_endpoint(_make_endpoint(svc_b.id))

        eps_a = db.get_endpoints_by_service(svc_a.id)
        eps_b = db.get_endpoints_by_service(svc_b.id)
        assert len(eps_a) == 2
        assert len(eps_b) == 1
        assert all(ep.service_id == svc_a.id for ep in eps_a)
        assert all(ep.service_id == svc_b.id for ep in eps_b)

    def test_get_calls_by_service(self, db: Database) -> None:
        """Filtering calls by service_id should return only matching rows."""
        svc_a = db.insert_service(_make_service("alpha"))
        svc_b = db.insert_service(_make_service("beta"))
        db.insert_call(_make_call(svc_a.id))
        db.insert_call(_make_call(svc_b.id))
        db.insert_call(_make_call(svc_b.id))

        calls_a = db.get_calls_by_service(svc_a.id)
        calls_b = db.get_calls_by_service(svc_b.id)
        assert len(calls_a) == 1
        assert len(calls_b) == 2

    def test_get_edges_by_source(self, db: Database) -> None:
        """Filtering edges by source service_id should return only matching rows."""
        svc_a = db.insert_service(_make_service("alpha"))
        svc_b = db.insert_service(_make_service("beta"))
        call_ab = db.insert_call(_make_call(svc_a.id))
        call_ba = db.insert_call(_make_call(svc_b.id))

        db.insert_edge(Edge(source_service_id=svc_a.id, target_service_id=svc_b.id, call_id=call_ab.id))
        db.insert_edge(Edge(source_service_id=svc_b.id, target_service_id=svc_a.id, call_id=call_ba.id))

        edges_a = db.get_edges_by_source(svc_a.id)
        edges_b = db.get_edges_by_source(svc_b.id)
        assert len(edges_a) == 1
        assert len(edges_b) == 1
        assert edges_a[0].source_service_id == svc_a.id
        assert edges_b[0].source_service_id == svc_b.id

    def test_get_by_service_returns_empty_for_nonexistent(self, db: Database) -> None:
        """Querying for a service_id with no data should return empty lists."""
        assert db.get_endpoints_by_service(999) == []
        assert db.get_calls_by_service(999) == []
        assert db.get_edges_by_source(999) == []


class TestGetServiceByName:
    def test_found(self, db: Database) -> None:
        """Looking up an existing service by name should return it."""
        db.insert_service(_make_service("gateway"))
        result = db.get_service_by_name("gateway")
        assert result is not None
        assert result.name == "gateway"

    def test_not_found(self, db: Database) -> None:
        """Looking up a nonexistent name should return None."""
        assert db.get_service_by_name("nonexistent") is None


class TestClear:
    def test_clear(self, db: Database) -> None:
        """Clear should remove all rows from all tables."""
        svc = db.insert_service(_make_service())
        db.insert_endpoint(_make_endpoint(svc.id))
        db.insert_call(_make_call(svc.id))
        call = db.insert_call(_make_call(svc.id))
        svc_b = db.insert_service(_make_service("beta"))
        db.insert_edge(Edge(source_service_id=svc.id, target_service_id=svc_b.id, call_id=call.id))

        db.clear()

        assert db.get_all_services() == []
        assert db.get_all_endpoints() == []
        assert db.get_all_calls() == []
        assert db.get_all_edges() == []

    def test_clear_allows_reinsert(self, db: Database) -> None:
        """After clearing, the same service name can be inserted again."""
        db.insert_service(_make_service("gateway"))
        db.clear()
        svc = db.insert_service(_make_service("gateway"))
        assert svc.id is not None
        assert len(db.get_all_services()) == 1


class TestContextManager:
    def test_context_manager(self, tmp_path: pathlib.Path) -> None:
        """Database should close cleanly when used as a context manager."""
        db_path = str(tmp_path / "ctx.db")
        with Database(db_path) as db:
            db.insert_service(_make_service())
            assert len(db.get_all_services()) == 1

        with pytest.raises(Exception):
            db.get_all_services()

    def test_context_manager_persists_data(self, tmp_path: pathlib.Path) -> None:
        """Data written in one context manager session should be readable in the next."""
        db_path = str(tmp_path / "persist.db")
        with Database(db_path) as db:
            db.insert_service(_make_service())

        with Database(db_path) as db:
            assert len(db.get_all_services()) == 1
            assert db.get_all_services()[0].name == "gateway"
