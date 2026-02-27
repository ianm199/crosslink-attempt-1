"""Graphviz DOT formatter for dependency graph visualization."""

from __future__ import annotations

from collections import defaultdict

from crosslink.models import Call, CallType, Edge, Endpoint, Service


def _sanitize_dot_id(name: str) -> str:
    """Replace characters that are invalid in DOT identifiers with underscores."""
    return name.replace("-", "_").replace(".", "_").replace(" ", "_")


def _determine_call_type(
    edge: Edge,
    endpoint_lookup: dict[int, Endpoint],
    call_lookup: dict[int, Call] | None = None,
) -> CallType:
    """
    Determine the call type for an edge based on its matched endpoint,
    falling back to the originating Call object when no endpoint is matched.
    """
    if edge.endpoint_id is not None and edge.endpoint_id in endpoint_lookup:
        ep = endpoint_lookup[edge.endpoint_id]
        if ep.proto_service is not None:
            return CallType.GRPC
        return CallType.HTTP
    if call_lookup is not None and edge.call_id in call_lookup:
        return call_lookup[edge.call_id].call_type
    return CallType.HTTP


def _collect_reachable_ids(
    root_id: int,
    adjacency: dict[int, set[int]],
) -> set[int]:
    """BFS from root_id to find all reachable service ids."""
    visited: set[int] = set()
    queue: list[int] = [root_id]

    while queue:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)
        for neighbor in adjacency.get(current, set()):
            if neighbor not in visited:
                queue.append(neighbor)

    return visited


def format_dot(
    services: list[Service],
    edges: list[Edge],
    endpoints: list[Endpoint],
    root_service_name: str | None = None,
    max_depth: int = 0,
    calls: list[Call] | None = None,
) -> str:
    """
    Format service dependencies as a Graphviz DOT directed graph.

    Produces output suitable for rendering with dot, neato, or other Graphviz tools.
    Each node represents a service labeled with its name and language.
    Each edge is labeled with the call type (HTTP, GRPC, or both).

    If root_service_name is set, only services reachable from that root are included.
    """
    service_lookup = {s.id: s for s in services}
    endpoint_lookup = {e.id: e for e in endpoints}
    call_lookup: dict[int, Call] | None = None
    if calls is not None:
        call_lookup = {c.id: c for c in calls}

    edge_types: dict[tuple[int, int], set[str]] = defaultdict(set)
    adjacency: dict[int, set[int]] = defaultdict(set)

    for edge in edges:
        call_type = _determine_call_type(edge, endpoint_lookup, call_lookup)
        edge_types[(edge.source_service_id, edge.target_service_id)].add(
            call_type.value.upper()
        )
        adjacency[edge.source_service_id].add(edge.target_service_id)

    if root_service_name is not None:
        root_id = None
        for sid, svc in service_lookup.items():
            if svc.name == root_service_name:
                root_id = sid
                break
        if root_id is None:
            return (
                "digraph crosslink {\n"
                f'    label="Service \'{root_service_name}\' not found";\n'
                "}"
            )
        reachable = _collect_reachable_ids(root_id, adjacency)
    else:
        reachable = set(service_lookup.keys())

    lines: list[str] = []
    lines.append("digraph crosslink {")
    lines.append("    rankdir=LR;")
    lines.append("    node [shape=box, style=rounded];")
    lines.append("")

    for sid in sorted(reachable):
        if sid not in service_lookup:
            continue
        svc = service_lookup[sid]
        dot_id = _sanitize_dot_id(svc.name)
        lang = svc.language.value.capitalize()
        lines.append(f'    {dot_id} [label="{svc.name}\\n({lang})"];')

    lines.append("")

    for (src_id, tgt_id), call_types in sorted(edge_types.items()):
        if src_id not in reachable or tgt_id not in reachable:
            continue
        if src_id not in service_lookup or tgt_id not in service_lookup:
            continue
        src_name = _sanitize_dot_id(service_lookup[src_id].name)
        tgt_name = _sanitize_dot_id(service_lookup[tgt_id].name)
        label = ", ".join(sorted(call_types))
        lines.append(f'    {src_name} -> {tgt_name} [label="{label}"];')

    lines.append("}")

    return "\n".join(lines)
