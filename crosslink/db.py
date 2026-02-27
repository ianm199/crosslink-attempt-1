"""SQLite storage layer for crosslink scan data."""

from __future__ import annotations

import sqlite3
from typing import Self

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

_SCHEMA = """
CREATE TABLE IF NOT EXISTS services (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL,
    framework TEXT NOT NULL,
    root_path TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS endpoints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    service_id INTEGER NOT NULL REFERENCES services(id),
    method TEXT NOT NULL,
    route TEXT NOT NULL,
    source_file TEXT NOT NULL,
    line_number INTEGER NOT NULL,
    proto_service TEXT,
    proto_method TEXT
);

CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    service_id INTEGER NOT NULL REFERENCES services(id),
    target TEXT NOT NULL,
    source_file TEXT NOT NULL,
    line_number INTEGER NOT NULL,
    call_type TEXT NOT NULL,
    http_method TEXT,
    proto_service TEXT,
    proto_method TEXT
);

CREATE TABLE IF NOT EXISTS edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_service_id INTEGER NOT NULL REFERENCES services(id),
    target_service_id INTEGER NOT NULL REFERENCES services(id),
    call_id INTEGER NOT NULL REFERENCES calls(id),
    endpoint_id INTEGER REFERENCES endpoints(id)
);
"""


class Database:
    """SQLite-backed storage for crosslink scan results."""

    def __init__(self, db_path: str = ".crosslink.db") -> None:
        """Open or create the database, enable WAL mode, and create tables."""
        self._conn = sqlite3.connect(db_path)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: type | None, exc_val: Exception | None, exc_tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def clear(self) -> None:
        """Drop all data for re-scanning."""
        self._conn.executescript(
            "DELETE FROM edges; DELETE FROM calls; DELETE FROM endpoints; DELETE FROM services;"
        )
        self._conn.commit()

    def insert_service(self, service: Service) -> Service:
        """Insert a service row and return the dataclass with id set."""
        cursor = self._conn.execute(
            "INSERT INTO services (name, language, framework, root_path) VALUES (?, ?, ?, ?)",
            (service.name, service.language.value, service.framework.value, service.root_path),
        )
        self._conn.commit()
        service.id = cursor.lastrowid
        return service

    def insert_endpoint(self, endpoint: Endpoint) -> Endpoint:
        """Insert an endpoint row and return the dataclass with id set."""
        cursor = self._conn.execute(
            "INSERT INTO endpoints (service_id, method, route, source_file, line_number, proto_service, proto_method) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                endpoint.service_id,
                endpoint.method.value,
                endpoint.route,
                endpoint.source_file,
                endpoint.line_number,
                endpoint.proto_service,
                endpoint.proto_method,
            ),
        )
        self._conn.commit()
        endpoint.id = cursor.lastrowid
        return endpoint

    def insert_call(self, call: Call) -> Call:
        """Insert a call row and return the dataclass with id set."""
        cursor = self._conn.execute(
            "INSERT INTO calls (service_id, target, source_file, line_number, call_type, http_method, proto_service, proto_method) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                call.service_id,
                call.target,
                call.source_file,
                call.line_number,
                call.call_type.value,
                call.http_method.value if call.http_method is not None else None,
                call.proto_service,
                call.proto_method,
            ),
        )
        self._conn.commit()
        call.id = cursor.lastrowid
        return call

    def insert_edge(self, edge: Edge) -> Edge:
        """Insert an edge row and return the dataclass with id set."""
        cursor = self._conn.execute(
            "INSERT INTO edges (source_service_id, target_service_id, call_id, endpoint_id) VALUES (?, ?, ?, ?)",
            (edge.source_service_id, edge.target_service_id, edge.call_id, edge.endpoint_id),
        )
        self._conn.commit()
        edge.id = cursor.lastrowid
        return edge

    def get_all_services(self) -> list[Service]:
        """Return every service in the database."""
        rows = self._conn.execute("SELECT id, name, language, framework, root_path FROM services").fetchall()
        return [self._row_to_service(row) for row in rows]

    def get_all_endpoints(self) -> list[Endpoint]:
        """Return every endpoint in the database."""
        rows = self._conn.execute(
            "SELECT id, service_id, method, route, source_file, line_number, proto_service, proto_method FROM endpoints"
        ).fetchall()
        return [self._row_to_endpoint(row) for row in rows]

    def get_all_calls(self) -> list[Call]:
        """Return every call in the database."""
        rows = self._conn.execute(
            "SELECT id, service_id, target, source_file, line_number, call_type, http_method, proto_service, proto_method FROM calls"
        ).fetchall()
        return [self._row_to_call(row) for row in rows]

    def get_all_edges(self) -> list[Edge]:
        """Return every edge in the database."""
        rows = self._conn.execute(
            "SELECT id, source_service_id, target_service_id, call_id, endpoint_id FROM edges"
        ).fetchall()
        return [self._row_to_edge(row) for row in rows]

    def get_endpoints_by_service(self, service_id: int) -> list[Endpoint]:
        """Return all endpoints belonging to a given service."""
        rows = self._conn.execute(
            "SELECT id, service_id, method, route, source_file, line_number, proto_service, proto_method "
            "FROM endpoints WHERE service_id = ?",
            (service_id,),
        ).fetchall()
        return [self._row_to_endpoint(row) for row in rows]

    def get_calls_by_service(self, service_id: int) -> list[Call]:
        """Return all calls originating from a given service."""
        rows = self._conn.execute(
            "SELECT id, service_id, target, source_file, line_number, call_type, http_method, proto_service, proto_method "
            "FROM calls WHERE service_id = ?",
            (service_id,),
        ).fetchall()
        return [self._row_to_call(row) for row in rows]

    def get_edges_by_source(self, service_id: int) -> list[Edge]:
        """Return all edges where the given service is the source."""
        rows = self._conn.execute(
            "SELECT id, source_service_id, target_service_id, call_id, endpoint_id "
            "FROM edges WHERE source_service_id = ?",
            (service_id,),
        ).fetchall()
        return [self._row_to_edge(row) for row in rows]

    def get_service_by_name(self, name: str) -> Service | None:
        """Return the service with the given name, or None if not found."""
        row = self._conn.execute(
            "SELECT id, name, language, framework, root_path FROM services WHERE name = ?",
            (name,),
        ).fetchone()
        if row is None:
            return None
        return self._row_to_service(row)

    @staticmethod
    def _row_to_service(row: tuple) -> Service:
        """Convert a database row tuple into a Service dataclass."""
        return Service(
            id=row[0],
            name=row[1],
            language=Language(row[2]),
            framework=Framework(row[3]),
            root_path=row[4],
        )

    @staticmethod
    def _row_to_endpoint(row: tuple) -> Endpoint:
        """Convert a database row tuple into an Endpoint dataclass."""
        return Endpoint(
            id=row[0],
            service_id=row[1],
            method=HttpMethod(row[2]),
            route=row[3],
            source_file=row[4],
            line_number=row[5],
            proto_service=row[6],
            proto_method=row[7],
        )

    @staticmethod
    def _row_to_call(row: tuple) -> Call:
        """Convert a database row tuple into a Call dataclass."""
        return Call(
            id=row[0],
            service_id=row[1],
            target=row[2],
            source_file=row[3],
            line_number=row[4],
            call_type=CallType(row[5]),
            http_method=HttpMethod(row[6]) if row[6] is not None else None,
            proto_service=row[7],
            proto_method=row[8],
        )

    @staticmethod
    def _row_to_edge(row: tuple) -> Edge:
        """Convert a database row tuple into an Edge dataclass."""
        return Edge(
            id=row[0],
            source_service_id=row[1],
            target_service_id=row[2],
            call_id=row[3],
            endpoint_id=row[4],
        )
