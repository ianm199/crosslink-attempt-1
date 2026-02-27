"""JSON formatter for machine-readable dependency output."""

from __future__ import annotations

import json
from collections import defaultdict

from crosslink.models import Call, CallType, Edge, Endpoint, Service


def format_json_tree(
    services: list[Service],
    edges: list[Edge],
    endpoints: list[Endpoint],
    root_service_name: str | None = None,
    max_depth: int = 0,
    calls: list[Call] | None = None,
) -> str:
    """
    Format service dependencies as a JSON document.

    Produces a JSON object containing:
    - services: array of service objects with their dependencies
    - edges: flat array of unique (source, target, call_type) triples
    - summary: total counts of services and edges

    If root_service_name is set, only that service appears in the services array.
    """
    service_lookup = {s.id: s for s in services}
    endpoint_lookup = {e.id: e for e in endpoints}
    call_lookup: dict[int, Call] = {}
    if calls is not None:
        call_lookup = {c.id: c for c in calls}

    outgoing: dict[int, dict[int, dict[CallType, list[str]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )

    flat_edges: list[dict[str, str]] = []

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

        target_id = edge.target_service_id
        if target_id not in service_lookup:
            continue

        if edge.source_service_id not in service_lookup:
            continue

        target_name = service_lookup[target_id].name
        source_name = service_lookup[edge.source_service_id].name

        _ = outgoing[edge.source_service_id][target_id][call_type]
        if detail and detail not in outgoing[edge.source_service_id][target_id][call_type]:
            outgoing[edge.source_service_id][target_id][call_type].append(detail)

        flat_edges.append({
            "source": source_name,
            "target": target_name,
            "call_type": call_type.value,
        })

    if root_service_name is not None:
        filtered_services = [s for s in services if s.name == root_service_name]
    else:
        filtered_services = list(services)

    services_data: list[dict] = []
    for svc in filtered_services:
        deps: list[dict] = []
        for target_id, type_map in outgoing.get(svc.id, {}).items():
            if target_id not in service_lookup:
                continue
            for call_type, methods in type_map.items():
                dep: dict = {
                    "target": service_lookup[target_id].name,
                    "call_type": call_type.value,
                }
                if methods:
                    dep["methods"] = methods
                deps.append(dep)

        services_data.append({
            "name": svc.name,
            "language": svc.language.value,
            "framework": svc.framework.value,
            "dependencies": deps,
        })

    seen_edge_keys: set[tuple[str, str, str]] = set()
    deduped_edges: list[dict[str, str]] = []
    for fe in flat_edges:
        key = (fe["source"], fe["target"], fe["call_type"])
        if key not in seen_edge_keys:
            seen_edge_keys.add(key)
            deduped_edges.append(fe)

    result = {
        "services": services_data,
        "edges": deduped_edges,
        "summary": {
            "total_services": len(filtered_services),
            "total_edges": len(deduped_edges),
        },
    }

    return json.dumps(result, indent=2)
