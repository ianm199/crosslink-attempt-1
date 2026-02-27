"""Tests for the crosslink CLI commands."""

from __future__ import annotations

import json
import pathlib

from typer.testing import CliRunner

from crosslink.cli import app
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

runner = CliRunner()

FIXTURE_PATH = str(pathlib.Path(__file__).parent / "fixtures" / "toy_microservices")


def test_scan_command(tmp_path: pathlib.Path) -> None:
    """Scan toy_microservices and verify exit code and output contains service count."""
    db_file = str(tmp_path / "test.db")
    result = runner.invoke(app, ["scan", FIXTURE_PATH, "--db", db_file])
    assert result.exit_code == 0
    assert "Services:" in result.output


def test_scan_creates_db(tmp_path: pathlib.Path) -> None:
    """Verify that scanning creates the database file."""
    db_file = str(tmp_path / "scan_creates.db")
    runner.invoke(app, ["scan", FIXTURE_PATH, "--db", db_file])
    assert pathlib.Path(db_file).exists()


def test_tree_command(tmp_path: pathlib.Path) -> None:
    """Scan then tree, verify output contains service names."""
    db_file = str(tmp_path / "tree_test.db")
    runner.invoke(app, ["scan", FIXTURE_PATH, "--db", db_file])
    result = runner.invoke(app, ["tree", "--db", db_file])
    assert result.exit_code == 0
    assert "gateway" in result.output


def test_tree_with_root(tmp_path: pathlib.Path) -> None:
    """Scan then tree --root gateway, verify output starts from gateway."""
    db_file = str(tmp_path / "tree_root.db")
    runner.invoke(app, ["scan", FIXTURE_PATH, "--db", db_file])
    result = runner.invoke(app, ["tree", "--db", db_file, "--root", "gateway"])
    assert result.exit_code == 0
    assert "gateway" in result.output


def test_tree_dot_format(tmp_path: pathlib.Path) -> None:
    """Scan then tree --format dot, verify output contains 'digraph'."""
    db_file = str(tmp_path / "tree_dot.db")
    runner.invoke(app, ["scan", FIXTURE_PATH, "--db", db_file])
    result = runner.invoke(app, ["tree", "--db", db_file, "--format", "dot"])
    assert result.exit_code == 0
    assert "digraph" in result.output


def test_tree_json_format(tmp_path: pathlib.Path) -> None:
    """Scan then tree --format json, verify valid JSON output."""
    db_file = str(tmp_path / "tree_json.db")
    runner.invoke(app, ["scan", FIXTURE_PATH, "--db", db_file])
    result = runner.invoke(app, ["tree", "--db", db_file, "--format", "json"])
    assert result.exit_code == 0
    parsed = json.loads(result.output)
    assert "services" in parsed


def test_cycles_no_cycles(tmp_path: pathlib.Path) -> None:
    """Scan toy_microservices (no cycles) and verify no cycles detected."""
    db_file = str(tmp_path / "cycles_none.db")
    runner.invoke(app, ["scan", FIXTURE_PATH, "--db", db_file])
    result = runner.invoke(app, ["cycles", "--db", db_file])
    assert result.exit_code == 0
    assert "No dependency cycles detected" in result.output


def test_cycles_with_cycles(tmp_path: pathlib.Path) -> None:
    """Create a DB with circular edges, run cycles, verify cycle is reported."""
    db_file = str(tmp_path / "cycles_yes.db")
    with Database(db_file) as db:
        svc_a = db.insert_service(
            Service(name="svc-a", language=Language.PYTHON, framework=Framework.FASTAPI, root_path="/a")
        )
        svc_b = db.insert_service(
            Service(name="svc-b", language=Language.PYTHON, framework=Framework.FASTAPI, root_path="/b")
        )

        call_ab = db.insert_call(
            Call(
                service_id=svc_a.id,
                target="http://svc-b/api",
                source_file="a.py",
                line_number=1,
                call_type=CallType.HTTP,
                http_method=HttpMethod.GET,
            )
        )
        call_ba = db.insert_call(
            Call(
                service_id=svc_b.id,
                target="http://svc-a/api",
                source_file="b.py",
                line_number=1,
                call_type=CallType.HTTP,
                http_method=HttpMethod.GET,
            )
        )

        db.insert_edge(
            Edge(source_service_id=svc_a.id, target_service_id=svc_b.id, call_id=call_ab.id)
        )
        db.insert_edge(
            Edge(source_service_id=svc_b.id, target_service_id=svc_a.id, call_id=call_ba.id)
        )

    result = runner.invoke(app, ["cycles", "--db", db_file])
    assert result.exit_code == 0
    assert "1" in result.output
    assert "svc-a" in result.output
    assert "svc-b" in result.output


def test_tree_no_db(tmp_path: pathlib.Path) -> None:
    """Run tree without scanning first, verify error message."""
    db_file = str(tmp_path / "nonexistent.db")
    result = runner.invoke(app, ["tree", "--db", db_file])
    assert result.exit_code == 1
    assert "No scan data found" in result.output


def test_cycles_no_db(tmp_path: pathlib.Path) -> None:
    """Run cycles without scanning first, verify error message."""
    db_file = str(tmp_path / "nonexistent.db")
    result = runner.invoke(app, ["cycles", "--db", db_file])
    assert result.exit_code == 1
    assert "No scan data found" in result.output
