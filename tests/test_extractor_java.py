"""Tests for the Java Spring Boot and gRPC extractors."""

import pathlib

import pytest

from crosslink.extractors.java import JavaClientExtractor, JavaServerExtractor
from crosslink.models import CallType, HttpMethod


@pytest.fixture
def server_extractor() -> JavaServerExtractor:
    return JavaServerExtractor()


@pytest.fixture
def client_extractor() -> JavaClientExtractor:
    return JavaClientExtractor()


class TestJavaServerExtractor:

    def test_spring_getmapping(self, server_extractor: JavaServerExtractor):
        source = b"""
@RestController
public class MyController {
    @GetMapping("/items")
    public String getItems() { return ""; }
}
"""
        endpoints = server_extractor.extract_endpoints(source, "MyController.java")
        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/items"
        assert endpoints[0].source_file == "MyController.java"

    def test_spring_postmapping(self, server_extractor: JavaServerExtractor):
        source = b"""
@RestController
public class MyController {
    @PostMapping("/items")
    public String createItem() { return ""; }
}
"""
        endpoints = server_extractor.extract_endpoints(source, "MyController.java")
        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.POST
        assert endpoints[0].route == "/items"

    def test_spring_request_mapping_with_method(self, server_extractor: JavaServerExtractor):
        source = b"""
@RestController
public class MyController {
    @RequestMapping(value = "/items/{id}", method = RequestMethod.GET)
    public String getItem() { return ""; }
}
"""
        endpoints = server_extractor.extract_endpoints(source, "MyController.java")
        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/items/{id}"

    def test_spring_class_level_prefix(self, server_extractor: JavaServerExtractor):
        source = b"""
@RestController
@RequestMapping("/api/v1")
public class MyController {
    @GetMapping("/items")
    public String getItems() { return ""; }

    @DeleteMapping("/items/{id}")
    public void deleteItem() { }
}
"""
        endpoints = server_extractor.extract_endpoints(source, "MyController.java")
        assert len(endpoints) == 2
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/api/v1/items"
        assert endpoints[1].method == HttpMethod.DELETE
        assert endpoints[1].route == "/api/v1/items/{id}"

    def test_grpc_impl_base(self, server_extractor: JavaServerExtractor):
        source = b"""
public class AdServiceImpl extends AdServiceGrpc.AdServiceImplBase {
    @Override
    public void getAds(AdRequest req, StreamObserver<AdResponse> responseObserver) {
        responseObserver.onNext(AdResponse.getDefaultInstance());
        responseObserver.onCompleted();
    }
}
"""
        endpoints = server_extractor.extract_endpoints(source, "AdServiceImpl.java")
        assert len(endpoints) == 1
        assert endpoints[0].route == "/AdService/getAds"
        assert endpoints[0].proto_service == "AdService"
        assert endpoints[0].proto_method == "getAds"
        assert endpoints[0].method == HttpMethod.POST

    def test_no_false_positives(self, server_extractor: JavaServerExtractor):
        source = b"""
public class UtilHelper {
    public String formatData(String input) {
        return input.toUpperCase();
    }
}
"""
        endpoints = server_extractor.extract_endpoints(source, "UtilHelper.java")
        assert len(endpoints) == 0


class TestJavaClientExtractor:

    def test_rest_template_get(self, client_extractor: JavaClientExtractor):
        source = b"""
public class MyClient {
    public void fetch() {
        RestTemplate restTemplate = new RestTemplate();
        String result = restTemplate.getForObject("http://inventory-service:8083/inventory", String.class);
    }
}
"""
        calls = client_extractor.extract_calls(source, "MyClient.java")
        assert len(calls) == 1
        assert calls[0].target == "http://inventory-service:8083/inventory"
        assert calls[0].http_method == HttpMethod.GET
        assert calls[0].call_type == CallType.HTTP

    def test_rest_template_post(self, client_extractor: JavaClientExtractor):
        source = b"""
public class MyClient {
    public void send() {
        RestTemplate restTemplate = new RestTemplate();
        restTemplate.postForObject("http://user-service:8080/users", request, String.class);
    }
}
"""
        calls = client_extractor.extract_calls(source, "MyClient.java")
        assert len(calls) == 1
        assert calls[0].target == "http://user-service:8080/users"
        assert calls[0].http_method == HttpMethod.POST
        assert calls[0].call_type == CallType.HTTP

    def test_grpc_stub_calls(self, client_extractor: JavaClientExtractor):
        source = b"""
public class MyClient {
    public void callGrpc() {
        ManagedChannel channel = ManagedChannelBuilder.forAddress("product-catalog", 3550).build();
        ProductCatalogServiceGrpc.ProductCatalogServiceBlockingStub stub = ProductCatalogServiceGrpc.newBlockingStub(channel);
        stub.listProducts(Empty.getDefaultInstance());
    }
}
"""
        calls = client_extractor.extract_calls(source, "MyClient.java")
        assert len(calls) == 1
        assert calls[0].target == "ProductCatalogService.listProducts"
        assert calls[0].call_type == CallType.GRPC
        assert calls[0].proto_service == "ProductCatalogService"
        assert calls[0].proto_method == "listProducts"

    def test_no_false_positives(self, client_extractor: JavaClientExtractor):
        source = b"""
public class UtilHelper {
    public String formatData(String input) {
        return input.toUpperCase();
    }
}
"""
        calls = client_extractor.extract_calls(source, "UtilHelper.java")
        assert len(calls) == 0


class TestFixtureOrderService:

    def test_fixture_order_service(
        self,
        server_extractor: JavaServerExtractor,
        client_extractor: JavaClientExtractor,
        toy_microservices_path: pathlib.Path,
    ):
        fixture_path = (
            toy_microservices_path
            / "order-service"
            / "src"
            / "main"
            / "java"
            / "com"
            / "example"
            / "OrderController.java"
        )
        source = fixture_path.read_bytes()
        file_path = str(fixture_path)

        endpoints = server_extractor.extract_endpoints(source, file_path)
        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/orders"

        calls = client_extractor.extract_calls(source, file_path)
        assert len(calls) == 2

        targets = sorted(c.target for c in calls)
        assert targets == [
            "http://inventory-service:8083/inventory",
            "http://user-service:8080/users",
        ]
        for call in calls:
            assert call.http_method == HttpMethod.GET
            assert call.call_type == CallType.HTTP
