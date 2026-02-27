"""Tests for the Go server and client extractors."""

from __future__ import annotations

import pathlib

import pytest

from crosslink.extractors.go import GoClientExtractor, GoServerExtractor
from crosslink.models import CallType, HttpMethod


@pytest.fixture
def server_extractor() -> GoServerExtractor:
    return GoServerExtractor()


@pytest.fixture
def client_extractor() -> GoClientExtractor:
    return GoClientExtractor()


GIN_ROUTES_SOURCE = b"""\
package main

import "github.com/gin-gonic/gin"

func main() {
    r := gin.Default()
    r.GET("/users", getUsers)
    r.POST("/users", createUser)
}
"""

GIN_ALL_METHODS_SOURCE = b"""\
package main

import "github.com/gin-gonic/gin"

func main() {
    r := gin.Default()
    r.GET("/a", h)
    r.POST("/b", h)
    r.PUT("/c", h)
    r.DELETE("/d", h)
    r.PATCH("/e", h)
    r.HEAD("/f", h)
    r.OPTIONS("/g", h)
}
"""

GORILLA_MUX_SOURCE = b"""\
package main

import "github.com/gorilla/mux"

func main() {
    r := mux.NewRouter()
    r.HandleFunc("/products", GetProducts).Methods("GET")
    r.HandleFunc("/products/{id}", GetProduct).Methods("GET")
    r.HandleFunc("/orders", CreateOrder).Methods("POST")
}
"""

NET_HTTP_SOURCE = b"""\
package main

import "net/http"

func main() {
    http.HandleFunc("/products", handleProducts)
    http.Handle("/api/", apiHandler)
}
"""

HTTP_GET_SOURCE = b"""\
package main

import "net/http"

func main() {
    resp, err := http.Get("http://auth-service:8082/validate")
    _ = resp
    _ = err
}
"""

HTTP_POST_SOURCE = b"""\
package main

import "net/http"

func main() {
    resp, err := http.Post("http://other-service/api", "application/json", body)
    _ = resp
    _ = err
}
"""

HTTP_NEW_REQUEST_SOURCE = b"""\
package main

import "net/http"

func main() {
    req, _ := http.NewRequest("GET", "http://service/path", nil)
    _ = req
}
"""

GRPC_SERVER_SOURCE = b"""\
package main

func main() {
    pb.RegisterProductCatalogServiceServer(grpcServer, &productCatalogServer{})
}

func (s *productCatalogServer) ListProducts(ctx context.Context, req *pb.Empty) (*pb.ListProductsResponse, error) {
    return nil, nil
}

func (s *productCatalogServer) GetProduct(ctx context.Context, req *pb.GetProductRequest) (*pb.Product, error) {
    return nil, nil
}
"""

GRPC_CLIENT_SOURCE = b"""\
package main

func main() {
    conn, _ := grpc.Dial("product-catalog:3550")
    client := pb.NewProductCatalogServiceClient(conn)
    resp, _ := client.ListProducts(ctx, &pb.Empty{})
    resp2, _ := client.GetProduct(ctx, &pb.GetProductRequest{})
}
"""

GRPC_CHAINED_SOURCE = b"""\
package main

func getProducts(ctx context.Context, conn *grpc.ClientConn) {
    resp, err := pb.NewProductCatalogServiceClient(conn).ListProducts(ctx, &pb.Empty{})
    _ = resp
    _ = err
}

func getCurrencies(ctx context.Context, conn *grpc.ClientConn) {
    currs, err := pb.NewCurrencyServiceClient(conn).GetSupportedCurrencies(ctx, &pb.Empty{})
    _ = currs
    _ = err
}
"""

GRPC_CHAINED_AND_ASSIGNED_SOURCE = b"""\
package main

func mixed(ctx context.Context, conn *grpc.ClientConn) {
    client := pb.NewCartServiceClient(conn)
    resp1, _ := client.GetCart(ctx, &pb.GetCartRequest{})
    resp2, _ := pb.NewProductCatalogServiceClient(conn).ListProducts(ctx, &pb.Empty{})
    _ = resp1
    _ = resp2
}
"""

NO_ROUTES_SOURCE = b"""\
package main

import "fmt"

func main() {
    fmt.Println("Hello, World!")
    x := 42 + 1
    _ = x
}
"""


class TestGoServerExtractor:
    def test_gin_routes(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(GIN_ROUTES_SOURCE, "main.go")
        assert len(endpoints) == 2
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/users"
        assert endpoints[1].method == HttpMethod.POST
        assert endpoints[1].route == "/users"

    def test_gin_method_mapping(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(GIN_ALL_METHODS_SOURCE, "main.go")
        assert len(endpoints) == 7
        expected = [
            (HttpMethod.GET, "/a"),
            (HttpMethod.POST, "/b"),
            (HttpMethod.PUT, "/c"),
            (HttpMethod.DELETE, "/d"),
            (HttpMethod.PATCH, "/e"),
            (HttpMethod.HEAD, "/f"),
            (HttpMethod.OPTIONS, "/g"),
        ]
        for ep, (method, route) in zip(endpoints, expected):
            assert ep.method == method
            assert ep.route == route

    def test_gorilla_mux_routes(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(GORILLA_MUX_SOURCE, "main.go")
        assert len(endpoints) == 3
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/products"
        assert endpoints[1].method == HttpMethod.GET
        assert endpoints[1].route == "/products/{id}"
        assert endpoints[2].method == HttpMethod.POST
        assert endpoints[2].route == "/orders"

    def test_net_http_handlefunc(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(NET_HTTP_SOURCE, "main.go")
        assert len(endpoints) == 2
        assert endpoints[0].method == HttpMethod.ANY
        assert endpoints[0].route == "/products"
        assert endpoints[1].method == HttpMethod.ANY
        assert endpoints[1].route == "/api/"

    def test_grpc_server_registration(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(GRPC_SERVER_SOURCE, "main.go")
        assert len(endpoints) == 2
        routes = {ep.route for ep in endpoints}
        assert "/ProductCatalogService/ListProducts" in routes
        assert "/ProductCatalogService/GetProduct" in routes
        for ep in endpoints:
            assert ep.proto_service == "ProductCatalogService"
            assert ep.proto_method in ("ListProducts", "GetProduct")
            assert ep.method == HttpMethod.ANY

    def test_no_false_positives(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(NO_ROUTES_SOURCE, "main.go")
        assert len(endpoints) == 0

    def test_source_file_propagated(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(GIN_ROUTES_SOURCE, "services/user/main.go")
        for ep in endpoints:
            assert ep.source_file == "services/user/main.go"

    def test_line_numbers(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(GIN_ROUTES_SOURCE, "main.go")
        assert endpoints[0].line_number > 0
        assert endpoints[1].line_number > endpoints[0].line_number

    def test_service_id_default(self, server_extractor: GoServerExtractor) -> None:
        endpoints = server_extractor.extract_endpoints(GIN_ROUTES_SOURCE, "main.go")
        for ep in endpoints:
            assert ep.service_id == 0


class TestGoClientExtractor:
    def test_http_get_call(self, client_extractor: GoClientExtractor) -> None:
        calls = client_extractor.extract_calls(HTTP_GET_SOURCE, "main.go")
        assert len(calls) == 1
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.GET
        assert calls[0].target == "http://auth-service:8082/validate"

    def test_http_post_call(self, client_extractor: GoClientExtractor) -> None:
        calls = client_extractor.extract_calls(HTTP_POST_SOURCE, "main.go")
        assert len(calls) == 1
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.POST
        assert calls[0].target == "http://other-service/api"

    def test_http_new_request(self, client_extractor: GoClientExtractor) -> None:
        calls = client_extractor.extract_calls(HTTP_NEW_REQUEST_SOURCE, "main.go")
        assert len(calls) == 1
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.GET
        assert calls[0].target == "http://service/path"

    def test_grpc_client_calls(self, client_extractor: GoClientExtractor) -> None:
        calls = client_extractor.extract_calls(GRPC_CLIENT_SOURCE, "main.go")
        assert len(calls) == 2
        targets = {c.target for c in calls}
        assert "ProductCatalogService.ListProducts" in targets
        assert "ProductCatalogService.GetProduct" in targets
        for c in calls:
            assert c.call_type == CallType.GRPC
            assert c.proto_service == "ProductCatalogService"
            assert c.proto_method in ("ListProducts", "GetProduct")

    def test_grpc_chained_calls(self, client_extractor: GoClientExtractor) -> None:
        """Detect gRPC calls chained directly on New*Client() without variable assignment."""
        calls = client_extractor.extract_calls(GRPC_CHAINED_SOURCE, "main.go")
        assert len(calls) == 2
        targets = {c.target for c in calls}
        assert "ProductCatalogService.ListProducts" in targets
        assert "CurrencyService.GetSupportedCurrencies" in targets
        for c in calls:
            assert c.call_type == CallType.GRPC
            assert c.proto_service in ("ProductCatalogService", "CurrencyService")

    def test_grpc_chained_and_assigned_mixed(self, client_extractor: GoClientExtractor) -> None:
        """Both variable-assigned and chained gRPC calls are detected in the same file."""
        calls = client_extractor.extract_calls(GRPC_CHAINED_AND_ASSIGNED_SOURCE, "main.go")
        assert len(calls) == 2
        targets = {c.target for c in calls}
        assert "CartService.GetCart" in targets
        assert "ProductCatalogService.ListProducts" in targets

    def test_no_false_positives(self, client_extractor: GoClientExtractor) -> None:
        calls = client_extractor.extract_calls(NO_ROUTES_SOURCE, "main.go")
        assert len(calls) == 0

    def test_source_file_propagated(self, client_extractor: GoClientExtractor) -> None:
        calls = client_extractor.extract_calls(HTTP_GET_SOURCE, "services/user/main.go")
        for c in calls:
            assert c.source_file == "services/user/main.go"

    def test_line_numbers(self, client_extractor: GoClientExtractor) -> None:
        calls = client_extractor.extract_calls(HTTP_GET_SOURCE, "main.go")
        assert calls[0].line_number > 0


class TestGoFixtureIntegration:
    def test_fixture_user_service(
        self,
        server_extractor: GoServerExtractor,
        client_extractor: GoClientExtractor,
        toy_microservices_path: pathlib.Path,
    ) -> None:
        """End-to-end test on the user-service toy fixture."""
        fixture = toy_microservices_path / "user-service" / "main.go"
        source = fixture.read_bytes()
        file_path = str(fixture)

        endpoints = server_extractor.extract_endpoints(source, file_path)
        assert len(endpoints) == 2
        routes = {(ep.method, ep.route) for ep in endpoints}
        assert (HttpMethod.GET, "/users") in routes
        assert (HttpMethod.GET, "/users/:id/auth") in routes

        calls = client_extractor.extract_calls(source, file_path)
        assert len(calls) == 1
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.GET
        assert calls[0].target == "http://auth-service:8082/validate"

    def test_fixture_chained_grpc(
        self,
        client_extractor: GoClientExtractor,
    ) -> None:
        """End-to-end test on the Online Boutique chained gRPC fixture."""
        fixture = pathlib.Path(__file__).parent / "fixtures" / "go_grpc_chained.go"
        source = fixture.read_bytes()
        file_path = str(fixture)

        calls = client_extractor.extract_calls(source, file_path)

        targets = {c.target for c in calls}
        expected_targets = {
            "CurrencyService.GetSupportedCurrencies",
            "ProductCatalogService.ListProducts",
            "CartService.GetCart",
            "ShippingService.GetQuote",
            "RecommendationService.ListRecommendations",
        }
        assert targets == expected_targets

        for c in calls:
            assert c.call_type == CallType.GRPC
            assert c.proto_service is not None
            assert c.proto_method is not None
