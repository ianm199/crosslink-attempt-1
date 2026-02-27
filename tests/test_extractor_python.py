"""Tests for the Python server and client extractors."""

from __future__ import annotations

import pathlib

import pytest

from crosslink.extractors.python import PythonClientExtractor, PythonServerExtractor
from crosslink.models import CallType, HttpMethod

FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "python_extractors"
TOY_GATEWAY = pathlib.Path(__file__).parent / "fixtures" / "toy_microservices" / "gateway" / "app.py"


@pytest.fixture
def server_extractor() -> PythonServerExtractor:
    return PythonServerExtractor()


@pytest.fixture
def client_extractor() -> PythonClientExtractor:
    return PythonClientExtractor()


class TestFlaskExtraction:
    def test_flask_route_extraction(self, server_extractor: PythonServerExtractor):
        """Verify two endpoints from the toy gateway with correct routes and methods."""
        source = TOY_GATEWAY.read_bytes()
        endpoints = server_extractor.extract_endpoints(source, str(TOY_GATEWAY))

        assert len(endpoints) == 2

        routes = {ep.route for ep in endpoints}
        assert routes == {"/users", "/orders"}

        for ep in endpoints:
            assert ep.method == HttpMethod.GET
            assert ep.service_id == 0
            assert ep.source_file == str(TOY_GATEWAY)

    def test_flask_multi_method(self, server_extractor: PythonServerExtractor):
        """A route with methods=['GET', 'POST'] should produce 2 endpoints."""
        source = (FIXTURES / "flask_multi_method.py").read_bytes()
        endpoints = server_extractor.extract_endpoints(source, "flask_multi_method.py")

        assert len(endpoints) == 2

        methods = {ep.method for ep in endpoints}
        assert methods == {HttpMethod.GET, HttpMethod.POST}

        for ep in endpoints:
            assert ep.route == "/orders"


class TestFastAPIExtraction:
    def test_fastapi_decorator(self, server_extractor: PythonServerExtractor):
        """Verify @app.get/post/delete style decorators."""
        source = (FIXTURES / "fastapi_app.py").read_bytes()
        endpoints = server_extractor.extract_endpoints(source, "fastapi_app.py")

        assert len(endpoints) == 3

        route_method_pairs = {(ep.route, ep.method) for ep in endpoints}
        assert ("/users", HttpMethod.GET) in route_method_pairs
        assert ("/users", HttpMethod.POST) in route_method_pairs
        assert ("/users/{user_id}", HttpMethod.DELETE) in route_method_pairs

    def test_fastapi_router(self, server_extractor: PythonServerExtractor):
        """Verify @router.post/get style decorators."""
        source = (FIXTURES / "fastapi_router.py").read_bytes()
        endpoints = server_extractor.extract_endpoints(source, "fastapi_router.py")

        assert len(endpoints) == 2

        by_route = {ep.route: ep for ep in endpoints}
        assert by_route["/orders"].method == HttpMethod.POST
        assert by_route["/orders/{order_id}"].method == HttpMethod.GET


class TestGRPCServicerExtraction:
    def test_grpc_servicer(self, server_extractor: PythonServerExtractor):
        """Verify gRPC servicer class produces endpoints with proto fields set."""
        source = (FIXTURES / "grpc_servicer.py").read_bytes()
        endpoints = server_extractor.extract_endpoints(source, "grpc_servicer.py")

        assert len(endpoints) == 3

        method_names = {ep.proto_method for ep in endpoints}
        assert method_names == {"ListProducts", "GetProduct", "SearchProducts"}

        for ep in endpoints:
            assert ep.proto_service == "ProductCatalog"
            assert ep.method == HttpMethod.POST
            assert ep.route.startswith("/ProductCatalog/")


class TestDjangoExtraction:
    def test_django_urlpatterns(self, server_extractor: PythonServerExtractor):
        """Verify Django path() and re_path() calls in urlpatterns."""
        source = (FIXTURES / "django_urls.py").read_bytes()
        endpoints = server_extractor.extract_endpoints(source, "django_urls.py")

        assert len(endpoints) == 3

        routes = {ep.route for ep in endpoints}
        assert "/users/" in routes
        assert "/users/<int:id>/" in routes
        assert "/orders/.*" in routes

        for ep in endpoints:
            assert ep.method == HttpMethod.ANY


class TestHTTPClientCalls:
    def test_requests_get(self, client_extractor: PythonClientExtractor):
        """Verify requests.get produces a Call with correct target and method."""
        source = (FIXTURES / "requests_calls.py").read_bytes()
        calls = client_extractor.extract_calls(source, "requests_calls.py")

        get_calls = [c for c in calls if c.http_method == HttpMethod.GET]
        assert len(get_calls) == 1
        assert get_calls[0].target == "http://user-service:8080/users"
        assert get_calls[0].call_type == CallType.HTTP

    def test_requests_post(self, client_extractor: PythonClientExtractor):
        """Verify requests.post produces a Call with POST method."""
        source = (FIXTURES / "requests_calls.py").read_bytes()
        calls = client_extractor.extract_calls(source, "requests_calls.py")

        post_calls = [c for c in calls if c.http_method == HttpMethod.POST]
        assert len(post_calls) == 1
        assert post_calls[0].target == "http://order-service:8081/orders"
        assert post_calls[0].call_type == CallType.HTTP

    def test_httpx_calls(self, client_extractor: PythonClientExtractor):
        """Verify httpx.get/post/put detection."""
        source = (FIXTURES / "httpx_calls.py").read_bytes()
        calls = client_extractor.extract_calls(source, "httpx_calls.py")

        assert len(calls) == 3

        methods = {c.http_method for c in calls}
        assert methods == {HttpMethod.GET, HttpMethod.POST, HttpMethod.PUT}

        targets = {c.target for c in calls}
        assert "http://some-service/api/items" in targets
        assert "http://some-service/api/items/1" in targets

        for c in calls:
            assert c.call_type == CallType.HTTP


class TestGRPCStubCalls:
    def test_grpc_stub_calls(self, client_extractor: PythonClientExtractor):
        """Verify stub.MethodName() produces gRPC calls."""
        source = (FIXTURES / "grpc_stub_calls.py").read_bytes()
        calls = client_extractor.extract_calls(source, "grpc_stub_calls.py")

        grpc_calls = [c for c in calls if c.call_type == CallType.GRPC]
        assert len(grpc_calls) == 2

        targets = {c.target for c in grpc_calls}
        assert targets == {
            "ProductCatalogService.ListProducts",
            "ProductCatalogService.GetProduct",
        }

        for c in grpc_calls:
            assert c.proto_service == "ProductCatalogService"
            assert c.proto_method in ("ListProducts", "GetProduct")

    def test_grpc_module_level_stub(self, client_extractor: PythonClientExtractor):
        """
        Verify that a stub assigned at module level (inside __main__ block)
        is tracked when called from a class method, matching the pattern
        used by Google Online Boutique's recommendation service.
        """
        source = (FIXTURES / "grpc_module_level_stub.py").read_bytes()
        calls = client_extractor.extract_calls(source, "grpc_module_level_stub.py")

        grpc_calls = [c for c in calls if c.call_type == CallType.GRPC]
        assert len(grpc_calls) == 1
        assert grpc_calls[0].target == "ProductCatalogService.ListProducts"
        assert grpc_calls[0].proto_service == "ProductCatalogService"
        assert grpc_calls[0].proto_method == "ListProducts"

    def test_grpc_from_import_stub(self, client_extractor: PythonClientExtractor):
        """
        Verify stub tracking when the Stub class is imported directly
        via 'from module import ServiceStub' rather than accessed as
        a dotted attribute.
        """
        source = (FIXTURES / "grpc_from_import_stub.py").read_bytes()
        calls = client_extractor.extract_calls(source, "grpc_from_import_stub.py")

        grpc_calls = [c for c in calls if c.call_type == CallType.GRPC]
        assert len(grpc_calls) == 2

        targets = {c.target for c in grpc_calls}
        assert targets == {
            "ProductCatalogService.ListProducts",
            "ProductCatalogService.GetProduct",
        }

    def test_grpc_self_stub(self, client_extractor: PythonClientExtractor):
        """
        Verify stub tracking when the stub is stored as an instance
        attribute (self.stub) and called via self.stub.Method().
        """
        source = (FIXTURES / "grpc_self_stub.py").read_bytes()
        calls = client_extractor.extract_calls(source, "grpc_self_stub.py")

        grpc_calls = [c for c in calls if c.call_type == CallType.GRPC]
        assert len(grpc_calls) == 2

        targets = {c.target for c in grpc_calls}
        assert targets == {
            "ProductCatalogService.ListProducts",
            "ProductCatalogService.GetProduct",
        }


class TestEdgeCases:
    def test_no_false_positives(
        self,
        server_extractor: PythonServerExtractor,
        client_extractor: PythonClientExtractor,
    ):
        """A file with no routes or calls produces empty lists."""
        source = (FIXTURES / "no_routes.py").read_bytes()

        endpoints = server_extractor.extract_endpoints(source, "no_routes.py")
        assert endpoints == []

        calls = client_extractor.extract_calls(source, "no_routes.py")
        assert calls == []


class TestFixtureGateway:
    def test_fixture_gateway(
        self,
        server_extractor: PythonServerExtractor,
        client_extractor: PythonClientExtractor,
    ):
        """End-to-end test reading the toy fixture and verifying exact output."""
        source = TOY_GATEWAY.read_bytes()
        file_path = str(TOY_GATEWAY)

        endpoints = server_extractor.extract_endpoints(source, file_path)
        assert len(endpoints) == 2

        ep_by_route = {ep.route: ep for ep in endpoints}
        assert ep_by_route["/users"].method == HttpMethod.GET
        assert ep_by_route["/users"].line_number == 10
        assert ep_by_route["/orders"].method == HttpMethod.GET
        assert ep_by_route["/orders"].line_number == 17

        calls = client_extractor.extract_calls(source, file_path)
        assert len(calls) == 2

        call_by_target = {c.target: c for c in calls}
        assert call_by_target["http://user-service:8080/users"].http_method == HttpMethod.GET
        assert call_by_target["http://user-service:8080/users"].call_type == CallType.HTTP
        assert call_by_target["http://order-service:8081/orders"].http_method == HttpMethod.GET
        assert call_by_target["http://order-service:8081/orders"].call_type == CallType.HTTP
