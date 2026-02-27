"""Tests for the .proto file parser."""

from __future__ import annotations

import os

from crosslink.proto_parser import (
    ProtoDefinitions,
    ProtoMethod,
    ProtoService,
    find_and_parse_protos,
    lookup_service_method,
    parse_proto_file,
)

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")
TEST_PROTO = os.path.join(FIXTURES_DIR, "test.proto")
MULTI_PROTO = os.path.join(FIXTURES_DIR, "multi_service.proto")
STREAMING_PROTO = os.path.join(FIXTURES_DIR, "streaming.proto")
EMPTY_PROTO = os.path.join(FIXTURES_DIR, "empty.proto")


def test_parse_single_service():
    """ProductCatalogService should have exactly 3 methods."""
    services = parse_proto_file(TEST_PROTO)
    catalog = [s for s in services if s.name == "ProductCatalogService"]
    assert len(catalog) == 1
    assert len(catalog[0].methods) == 3


def test_parse_multiple_services():
    """test.proto defines two services: ProductCatalogService and RecommendationService."""
    services = parse_proto_file(TEST_PROTO)
    names = {s.name for s in services}
    assert names == {"ProductCatalogService", "RecommendationService"}


def test_method_details():
    """Verify method names, input types, and output types are extracted correctly."""
    services = parse_proto_file(TEST_PROTO)
    catalog = [s for s in services if s.name == "ProductCatalogService"][0]

    expected = [
        ProtoMethod("ListProducts", "google.protobuf.Empty", "ListProductsResponse"),
        ProtoMethod("GetProduct", "GetProductRequest", "Product"),
        ProtoMethod("SearchProducts", "SearchProductsRequest", "SearchProductsResponse"),
    ]
    assert catalog.methods == expected


def test_package_extraction():
    """Package should be extracted from the package declaration."""
    services = parse_proto_file(TEST_PROTO)
    assert all(s.package == "hipstershop" for s in services)

    shipping_services = parse_proto_file(MULTI_PROTO)
    assert all(s.package == "shipping" for s in shipping_services)


def test_find_and_parse_protos():
    """Scanning fixtures directory should find all .proto files and parse all services."""
    definitions = find_and_parse_protos(FIXTURES_DIR)
    service_names = {s.name for s in definitions.services}
    assert "ProductCatalogService" in service_names
    assert "RecommendationService" in service_names
    assert "ShippingService" in service_names
    assert "ChatService" in service_names


def test_find_and_parse_protos_with_proto_dir():
    """When proto_dir is specified, it should be used instead of root_path."""
    definitions = find_and_parse_protos("/nonexistent", proto_dir=FIXTURES_DIR)
    assert len(definitions.services) > 0


def test_lookup_service_method():
    """Lookup should return the correct service for a known service+method pair."""
    definitions = find_and_parse_protos(FIXTURES_DIR)
    result = lookup_service_method(definitions, "ProductCatalogService", "GetProduct")
    assert result is not None
    assert result.name == "ProductCatalogService"
    assert result.package == "hipstershop"


def test_lookup_nonexistent():
    """Lookup should return None for unknown service or method names."""
    definitions = find_and_parse_protos(FIXTURES_DIR)
    assert lookup_service_method(definitions, "NoSuchService", "GetProduct") is None
    assert lookup_service_method(definitions, "ProductCatalogService", "NoSuchMethod") is None


def test_stream_handling():
    """The stream keyword should be stripped from input and output types."""
    services = parse_proto_file(STREAMING_PROTO)
    assert len(services) == 1
    chat = services[0]
    assert chat.name == "ChatService"
    assert chat.package == "streaming"

    send_msg = chat.methods[0]
    assert send_msg.name == "SendMessage"
    assert send_msg.input_type == "ChatMessage"
    assert send_msg.output_type == "ChatResponse"

    subscribe = chat.methods[1]
    assert subscribe.name == "Subscribe"
    assert subscribe.input_type == "SubscribeRequest"
    assert subscribe.output_type == "EventStream"


def test_empty_file():
    """Parsing an empty or comment-only proto file should return an empty list."""
    services = parse_proto_file(EMPTY_PROTO)
    assert services == []
