"""Tree-style text formatter for dependency output."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from crosslink.models import Call, CallType, Edge, Endpoint, Service


@dataclass
class _EdgeLabel:
    """Describes a grouped dependency from one service to another with call details."""

    target_name: str
    call_type: CallType
    details: list[str] = field(default_factory=list)


def _build_endpoint_lookup(endpoints: list[Endpoint]) -> dict[int, Endpoint]:
    """Map endpoint id to Endpoint dataclass."""
    return {e.id: e for e in endpoints}


def _build_service_lookup(services: list[Service]) -> dict[int, Service]:
    """Map service id to Service dataclass."""
    return {s.id: s for s in services}


def _name_to_id(name: str, service_lookup: dict[int, Service]) -> int | None:
    """Find the service id for a given service name."""
    for sid, svc in service_lookup.items():
        if svc.name == name:
            return sid
    return None


def _build_adjacency(
    services: list[Service],
    edges: list[Edge],
    endpoints: list[Endpoint],
    calls: list[Call] | None = None,
) -> dict[int, list[_EdgeLabel]]:
    """
    Build a mapping from source_service_id to a deduplicated list of edge labels.

    Groups edges by (source, target, call_type) and collects method/route details
    from matched endpoints. When an edge has no matched endpoint, the call type
    is determined from the originating Call object.
    """
    service_lookup = _build_service_lookup(services)
    endpoint_lookup = _build_endpoint_lookup(endpoints)
    call_lookup: dict[int, Call] = {}
    if calls is not None:
        call_lookup = {c.id: c for c in calls}

    grouped: dict[tuple[int, int, CallType], list[str]] = defaultdict(list)

    for edge in edges:
        if edge.endpoint_id is not None and edge.endpoint_id in endpoint_lookup:
            ep = endpoint_lookup[edge.endpoint_id]
            if ep.proto_service is not None:
                call_type = CallType.GRPC
                detail = ep.proto_method if ep.proto_method else ep.proto_service
            else:
                call_type = CallType.HTTP
                detail = f"{ep.method.value} {ep.route}"
        elif edge.call_id in call_lookup:
            call = call_lookup[edge.call_id]
            call_type = call.call_type
            if call_type is CallType.GRPC and call.proto_method:
                detail = call.proto_method
            else:
                detail = ""
        else:
            call_type = CallType.HTTP
            detail = ""

        key = (edge.source_service_id, edge.target_service_id, call_type)
        if key not in grouped:
            grouped[key] = []
        if detail and detail not in grouped[key]:
            grouped[key].append(detail)

    adjacency: dict[int, list[_EdgeLabel]] = defaultdict(list)
    for (source_id, target_id, call_type), details in grouped.items():
        if target_id not in service_lookup:
            continue
        target_name = service_lookup[target_id].name
        adjacency[source_id].append(
            _EdgeLabel(target_name=target_name, call_type=call_type, details=details)
        )

    return adjacency


def _format_edge_label(label: _EdgeLabel) -> str:
    """Format a single edge label like 'gRPC: Method1, Method2' or 'HTTP: GET /path'."""
    type_str = label.call_type.value.upper()
    if label.details:
        return f"{type_str}: {', '.join(label.details)}"
    return type_str


def _render_service_subtree(
    service_id: int,
    service_lookup: dict[int, Service],
    adjacency: dict[int, list[_EdgeLabel]],
    prefix: str,
    is_last: bool,
    max_depth: int,
    current_depth: int,
) -> list[str]:
    """
    Render a service and its dependency arrows as lines in a text tree.

    Returns a list of formatted lines with box-drawing characters.
    """
    lines: list[str] = []
    svc = service_lookup[service_id]
    lang_display = svc.language.value.capitalize()

    if current_depth == 0:
        lines.append(f"{svc.name} ({lang_display})")
        child_prefix = ""
    else:
        connector = "\u2514\u2500\u2500 " if is_last else "\u251c\u2500\u2500 "
        lines.append(f"{prefix}{connector}{svc.name} ({lang_display})")
        child_prefix = prefix + ("    " if is_last else "\u2502   ")

    if max_depth > 0 and current_depth >= max_depth:
        return lines

    labels = adjacency.get(service_id, [])
    for i, label in enumerate(labels):
        is_last_label = i == len(labels) - 1
        connector = "\u2514\u2500\u2500 " if is_last_label else "\u251c\u2500\u2500 "
        arrow_text = f"\u2192 {label.target_name} ({_format_edge_label(label)})"
        lines.append(f"{child_prefix}{connector}{arrow_text}")

    return lines


def format_tree(
    services: list[Service],
    edges: list[Edge],
    endpoints: list[Endpoint],
    root_service_name: str | None = None,
    max_depth: int = 0,
    calls: list[Call] | None = None,
) -> str:
    """
    Format service dependencies as a text tree with box-drawing characters.

    Each service is shown with its language, followed by arrow lines for each
    dependency target grouped by call type.

    If root_service_name is set, only that service's subtree is shown.
    If max_depth is positive, the tree is limited to that many levels of nesting.
    A max_depth of 0 means unlimited.
    """
    service_lookup = _build_service_lookup(services)
    adjacency = _build_adjacency(services, edges, endpoints, calls)

    if root_service_name is not None:
        root_id = _name_to_id(root_service_name, service_lookup)
        if root_id is None:
            return f"Service '{root_service_name}' not found."
        service_ids = [root_id]
    else:
        targets = {label.target_name for labels in adjacency.values() for label in labels}
        target_ids: set[int] = set()
        for name in targets:
            tid = _name_to_id(name, service_lookup)
            if tid is not None:
                target_ids.add(tid)

        roots = [s.id for s in services if s.id not in target_ids]
        non_roots = [s.id for s in services if s.id in target_ids]
        service_ids = roots + non_roots

    lines: list[str] = []
    for i, sid in enumerate(service_ids):
        is_last = i == len(service_ids) - 1
        subtree = _render_service_subtree(
            service_id=sid,
            service_lookup=service_lookup,
            adjacency=adjacency,
            prefix="",
            is_last=is_last,
            max_depth=max_depth,
            current_depth=0,
        )
        lines.extend(subtree)

    return "\n".join(lines)
