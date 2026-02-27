"""Rich table formatter for dependency output."""

from __future__ import annotations

from io import StringIO

from rich.console import Console
from rich.table import Table

from crosslink.models import Edge, Endpoint, Service


def format_table(
    services: list[Service],
    edges: list[Edge],
    endpoints: list[Endpoint],
    root_service_name: str | None = None,
    max_depth: int = 0,
) -> str:
    """
    Format service dependencies as a Rich table rendered to a string.

    Shows each service with its language, framework, and the count of unique
    target services it depends on.

    If root_service_name is set, only that service is shown in the table.
    """
    dep_counts: dict[int, int] = {}
    for svc in services:
        targets: set[int] = set()
        for edge in edges:
            if edge.source_service_id == svc.id:
                targets.add(edge.target_service_id)
        dep_counts[svc.id] = len(targets)

    if root_service_name is not None:
        display_services = [s for s in services if s.name == root_service_name]
    else:
        display_services = list(services)

    table = Table()
    table.add_column("Service")
    table.add_column("Language")
    table.add_column("Framework")
    table.add_column("Dependencies")

    for svc in display_services:
        count = dep_counts.get(svc.id, 0)
        count_label = f"{count} service{'s' if count != 1 else ''}"
        table.add_row(
            svc.name,
            svc.language.value.capitalize(),
            svc.framework.value,
            count_label,
        )

    buf = StringIO()
    console = Console(file=buf, force_terminal=True, width=120)
    console.print(table)
    return buf.getvalue()
