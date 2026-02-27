"""Resolves outbound calls to target service endpoints, producing edges."""

from __future__ import annotations

from urllib.parse import urlparse

from crosslink.db import Database
from crosslink.models import Call, CallType, Edge, Endpoint, Service
from crosslink.proto_parser import ProtoDefinitions


def _normalize_service_name(name: str) -> str:
    """
    Normalize a service name for flexible matching by lowercasing
    and converting hyphens to underscores.
    """
    return name.lower().replace("-", "_")


def _parse_http_target(target: str) -> tuple[str, str]:
    """
    Extract the hostname (without port) and path from an HTTP target URL.

    Handles URLs with or without a scheme.
    Returns (hostname, path) where path is normalized to have no trailing slash.
    """
    if "://" not in target:
        target = "http://" + target
    parsed = urlparse(target)
    hostname = parsed.hostname
    path = parsed.path.rstrip("/")
    if not path:
        path = "/"
    return hostname, path


def _build_service_lookup(services: list[Service]) -> dict[str, Service]:
    """
    Build a lookup dictionary mapping normalized service names to Service objects.
    """
    lookup: dict[str, Service] = {}
    for svc in services:
        normalized = _normalize_service_name(svc.name)
        lookup[normalized] = svc
    return lookup


def _find_service_by_hostname(
    hostname: str, lookup: dict[str, Service]
) -> Service | None:
    """
    Find a service whose normalized name matches the given hostname.
    """
    normalized = _normalize_service_name(hostname)
    return lookup.get(normalized)


def _find_matching_endpoint(
    endpoints: list[Endpoint],
    target_service_id: int,
    call: Call,
) -> Endpoint | None:
    """
    Find an endpoint belonging to the target service that matches the call.

    For HTTP calls, matches on route and HTTP method.
    For gRPC calls, matches on proto_service and proto_method.
    """
    for ep in endpoints:
        if ep.service_id != target_service_id:
            continue
        if call.call_type is CallType.HTTP:
            _, path = _parse_http_target(call.target)
            if ep.route == path and (
                ep.method == call.http_method or ep.method.value == "ANY"
            ):
                return ep
        elif call.call_type is CallType.GRPC:
            if (
                ep.proto_service == call.proto_service
                and ep.proto_method == call.proto_method
            ):
                return ep
    return None


def _match_grpc_service_name(
    proto_service: str, service_lookup: dict[str, Service]
) -> Service | None:
    """
    Match a gRPC proto service name to a known service by normalizing
    the name and trying progressively shorter variants.

    Tries:
    1. Direct lowercase match: "ProductCatalogService" -> "productcatalogservice"
    2. Without "Service" suffix: "ProductCatalogService" -> "productcatalog"
    3. With "service" suffix re-added: "productcatalog" + "service" -> "productcatalogservice"

    All lookups also normalize hyphens to underscores to match the
    existing _build_service_lookup normalization.
    """
    normalized = _normalize_service_name(proto_service)

    if normalized in service_lookup:
        return service_lookup[normalized]

    if normalized.endswith("service"):
        stem = normalized[: -len("service")]
        if stem in service_lookup:
            return service_lookup[stem]

    if not normalized.endswith("service"):
        with_suffix = normalized + "service"
        if with_suffix in service_lookup:
            return service_lookup[with_suffix]

    return None


class Resolver:
    """
    Matches outbound calls to service endpoints and creates edges
    representing service-to-service dependencies.
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    def resolve(
        self, proto_definitions: ProtoDefinitions | None = None
    ) -> list[Edge]:
        """
        Match all calls against all endpoints and create edges.

        Reads services, endpoints, and calls from the database.
        Writes resolved edges back to the database.
        Returns the list of created edges.
        """
        services = self._db.get_all_services()
        endpoints = self._db.get_all_endpoints()
        calls = self._db.get_all_calls()

        service_lookup = _build_service_lookup(services)

        service_by_id: dict[int, Service] = {}
        for svc in services:
            service_by_id[svc.id] = svc

        edges: list[Edge] = []

        for call in calls:
            target_service = self._resolve_target_service(
                call, service_lookup, proto_definitions
            )
            if target_service is None:
                continue

            endpoint = _find_matching_endpoint(
                endpoints, target_service.id, call
            )

            edge = Edge(
                source_service_id=call.service_id,
                target_service_id=target_service.id,
                call_id=call.id,
                endpoint_id=endpoint.id if endpoint is not None else None,
            )
            edge = self._db.insert_edge(edge)
            edges.append(edge)

        return edges

    def _resolve_target_service(
        self,
        call: Call,
        service_lookup: dict[str, Service],
        proto_definitions: ProtoDefinitions | None,
    ) -> Service | None:
        """
        Determine which service a call is targeting.

        For HTTP calls, parses the hostname from the URL.
        For gRPC calls, uses proto_service to find the implementing service.
        """
        if call.call_type is CallType.HTTP:
            return self._resolve_http_target(call, service_lookup)
        if call.call_type is CallType.GRPC:
            return self._resolve_grpc_target(
                call, service_lookup, proto_definitions
            )
        return None

    def _resolve_http_target(
        self,
        call: Call,
        service_lookup: dict[str, Service],
    ) -> Service | None:
        """
        Resolve an HTTP call to a target service by parsing the hostname
        from the URL and matching against known service names.
        """
        hostname, _ = _parse_http_target(call.target)
        return _find_service_by_hostname(hostname, service_lookup)

    def _resolve_grpc_target(
        self,
        call: Call,
        service_lookup: dict[str, Service],
        proto_definitions: ProtoDefinitions | None,
    ) -> Service | None:
        """
        Resolve a gRPC call to a target service.

        First tries to find an endpoint with matching proto_service and
        proto_method metadata. If that fails, falls back to matching the
        proto service name directly against known service directory names
        using normalized name matching.
        """
        if call.proto_service is None:
            return None

        endpoints = self._db.get_all_endpoints()
        for ep in endpoints:
            if (
                ep.proto_service == call.proto_service
                and ep.proto_method == call.proto_method
            ):
                all_services = self._db.get_all_services()
                for svc in all_services:
                    if svc.id == ep.service_id:
                        return svc

        return _match_grpc_service_name(call.proto_service, service_lookup)
