"""CLI entry point for crosslink — maps microservice dependencies via static analysis."""

from __future__ import annotations

import os
from collections import Counter

import typer
from rich.console import Console

from crosslink.db import Database
from crosslink.extractors.registry import create_default_registry
from crosslink.formatters.dot import format_dot
from crosslink.formatters.json_fmt import format_json_tree
from crosslink.formatters.tree import format_tree
from crosslink.models import Edge, Service
from crosslink.resolver import Resolver
from crosslink.scanner import Scanner

app = typer.Typer(name="crosslink", help="Map microservice dependencies via static analysis.")
console = Console()


@app.command()
def scan(
    path: str = typer.Argument(..., help="Root directory to scan"),
    db_path: str = typer.Option(".crosslink.db", "--db", help="Database file path"),
    exclude: list[str] = typer.Option(None, "--exclude", help="Directories to exclude"),
    proto_dir: str = typer.Option(None, "--proto-dir", help="Directory containing .proto files"),
) -> None:
    """Scan a directory tree and store discovered services, endpoints, and calls."""
    with Database(db_path) as db:
        db.clear()

        registry = create_default_registry()
        scanner = Scanner(registry, db)

        with console.status("[bold green]Scanning..."):
            result = scanner.scan(path, exclude if exclude else None, proto_dir)

        resolver = Resolver(db)
        with console.status("[bold green]Resolving dependencies..."):
            edges = resolver.resolve(result.proto_definitions)

        language_counts: Counter[str] = Counter()
        for svc in result.services:
            language_counts[svc.language.value] += 1

        lang_summary = ", ".join(
            f"{count} {lang}" for lang, count in language_counts.most_common()
        )

        console.print(f"\n[bold]Services:[/bold] {len(result.services)} ({lang_summary})")
        console.print(f"[bold]Endpoints:[/bold] {len(result.endpoints)}")
        console.print(f"[bold]Calls:[/bold] {len(result.calls)}")
        console.print(f"[bold]Edges resolved:[/bold] {len(edges)}")
        console.print(f"\nStored in {db_path}")


@app.command()
def tree(
    db_path: str = typer.Option(".crosslink.db", "--db", help="Database file path"),
    root: str = typer.Option(None, "--root", help="Root service to start from"),
    depth: int = typer.Option(0, "--depth", help="Max depth (0 = unlimited)"),
    format: str = typer.Option("text", "--format", "-f", help="Output format: text, json, dot"),
) -> None:
    """Display the dependency tree."""
    if not os.path.exists(db_path):
        console.print("[red]No scan data found. Run 'crosslink scan <path>' first.[/red]")
        raise typer.Exit(code=1)

    with Database(db_path) as db:
        services = db.get_all_services()
        edges = db.get_all_edges()
        endpoints = db.get_all_endpoints()
        calls = db.get_all_calls()

    if not services:
        console.print("[yellow]No services found in the database.[/yellow]")
        raise typer.Exit(code=0)

    formatters = {
        "text": format_tree,
        "dot": format_dot,
        "json": format_json_tree,
    }

    formatter = formatters.get(format)
    if formatter is None:
        console.print(f"[red]Unknown format: {format}. Choose from: text, json, dot[/red]")
        raise typer.Exit(code=1)

    output = formatter(services, edges, endpoints, root, depth, calls=calls)
    console.print(output)


@app.command()
def cycles(
    db_path: str = typer.Option(".crosslink.db", "--db", help="Database file path"),
    format: str = typer.Option("text", "--format", "-f", help="Output format: text, json"),
) -> None:
    """Detect and display circular dependencies."""
    if not os.path.exists(db_path):
        console.print("[red]No scan data found. Run 'crosslink scan <path>' first.[/red]")
        raise typer.Exit(code=1)

    with Database(db_path) as db:
        services = db.get_all_services()
        edges = db.get_all_edges()

    service_map: dict[int, Service] = {s.id: s for s in services}
    adjacency: dict[int, set[int]] = {}
    for edge in edges:
        adjacency.setdefault(edge.source_service_id, set()).add(edge.target_service_id)

    found_cycles = _find_cycles(adjacency, set(service_map.keys()))

    if not found_cycles:
        console.print("[green]No dependency cycles detected.[/green]")
        console.print(f"{len(services)} services, {len(edges)} edges — all acyclic.")
        return

    if format == "json":
        import json
        cycle_data = []
        for cycle in found_cycles:
            cycle_names = [service_map[sid].name for sid in cycle]
            cycle_data.append(cycle_names)
        console.print(json.dumps({"cycles": cycle_data}, indent=2))
        return

    console.print(f"[red bold]Found {len(found_cycles)} dependency cycle(s):[/red bold]\n")
    for i, cycle in enumerate(found_cycles, 1):
        cycle_names = [service_map[sid].name for sid in cycle]
        chain = " -> ".join(cycle_names + [cycle_names[0]])
        console.print(f"  {i}. {chain}")


def _find_cycles(
    adjacency: dict[int, set[int]],
    all_nodes: set[int],
) -> list[list[int]]:
    """
    Find all distinct cycles in a directed graph using DFS.

    Returns a list of cycles, where each cycle is a list of service IDs
    forming a circular dependency chain.
    """
    WHITE, GRAY, BLACK = 0, 1, 2
    color: dict[int, int] = {node: WHITE for node in all_nodes}
    path: list[int] = []
    found: list[list[int]] = []
    seen_cycle_sets: list[frozenset[int]] = []

    def dfs(node: int) -> None:
        color[node] = GRAY
        path.append(node)

        for neighbor in adjacency.get(node, set()):
            if color[neighbor] == GRAY:
                cycle_start = path.index(neighbor)
                cycle = path[cycle_start:]
                cycle_set = frozenset(cycle)
                if cycle_set not in seen_cycle_sets:
                    seen_cycle_sets.append(cycle_set)
                    found.append(list(cycle))
            elif color[neighbor] == WHITE:
                dfs(neighbor)

        path.pop()
        color[node] = BLACK

    for node in sorted(all_nodes):
        if color[node] == WHITE:
            dfs(node)

    return found


if __name__ == "__main__":
    app()
