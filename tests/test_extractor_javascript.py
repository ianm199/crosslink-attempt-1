"""Tests for JavaScript/TypeScript server and client extractors."""

import pathlib

from crosslink.extractors.javascript import (
    JavaScriptClientExtractor,
    JavaScriptServerExtractor,
    TypeScriptClientExtractor,
    TypeScriptServerExtractor,
)
from crosslink.models import CallType, HttpMethod, Language


class TestJavaScriptServerExtractor:
    def test_express_get(self) -> None:
        source = b'''
const express = require('express');
const app = express();
app.get('/inventory', (req, res) => {
    res.json({ items: [] });
});
'''
        extractor = JavaScriptServerExtractor()
        endpoints = extractor.extract_endpoints(source, "app.js")

        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/inventory"
        assert endpoints[0].source_file == "app.js"

    def test_express_post(self) -> None:
        source = b'''
const app = require('express')();
app.post('/orders', (req, res) => {
    res.status(201).json({});
});
'''
        extractor = JavaScriptServerExtractor()
        endpoints = extractor.extract_endpoints(source, "app.js")

        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.POST
        assert endpoints[0].route == "/orders"

    def test_express_router(self) -> None:
        source = b'''
const express = require('express');
const router = express.Router();
router.get('/users', getUsers);
router.post('/users', createUser);
'''
        extractor = JavaScriptServerExtractor()
        endpoints = extractor.extract_endpoints(source, "routes.js")

        assert len(endpoints) == 2
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/users"
        assert endpoints[1].method == HttpMethod.POST
        assert endpoints[1].route == "/users"

    def test_fastify_routes(self) -> None:
        source = b'''
const fastify = require('fastify')();
fastify.get('/products', async (request, reply) => {
    return { products: [] };
});
fastify.post('/orders', async (request, reply) => {
    return { created: true };
});
'''
        extractor = JavaScriptServerExtractor()
        endpoints = extractor.extract_endpoints(source, "server.js")

        assert len(endpoints) == 2
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/products"
        assert endpoints[1].method == HttpMethod.POST
        assert endpoints[1].route == "/orders"

    def test_app_listen_not_endpoint(self) -> None:
        """Verify that app.listen() is NOT extracted as an endpoint."""
        source = b'''
const app = require('express')();
app.listen(3000, () => {
    console.log('Server running');
});
'''
        extractor = JavaScriptServerExtractor()
        endpoints = extractor.extract_endpoints(source, "app.js")

        assert len(endpoints) == 0

    def test_no_false_positives_server(self) -> None:
        source = b'''
const x = 42;
console.log('hello');
const arr = [1, 2, 3];
function greet(name) { return "Hello " + name; }
'''
        extractor = JavaScriptServerExtractor()
        endpoints = extractor.extract_endpoints(source, "util.js")

        assert len(endpoints) == 0


class TestJavaScriptClientExtractor:
    def test_fetch_call(self) -> None:
        source = b'''
const response = await fetch('http://user-service:8080/users');
'''
        extractor = JavaScriptClientExtractor()
        calls = extractor.extract_calls(source, "client.js")

        assert len(calls) == 1
        assert calls[0].target == "http://user-service:8080/users"
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.GET
        assert calls[0].source_file == "client.js"

    def test_axios_get(self) -> None:
        source = b'''
const result = await axios.get('http://product-service/api/products');
'''
        extractor = JavaScriptClientExtractor()
        calls = extractor.extract_calls(source, "client.js")

        assert len(calls) == 1
        assert calls[0].target == "http://product-service/api/products"
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.GET

    def test_axios_post(self) -> None:
        source = b'''
const result = await axios.post('http://order-service/api/orders', data);
'''
        extractor = JavaScriptClientExtractor()
        calls = extractor.extract_calls(source, "client.js")

        assert len(calls) == 1
        assert calls[0].target == "http://order-service/api/orders"
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.POST

    def test_no_false_positives_client(self) -> None:
        source = b'''
const x = 42;
console.log('hello');
const arr = [1, 2, 3];
function greet(name) { return "Hello " + name; }
'''
        extractor = JavaScriptClientExtractor()
        calls = extractor.extract_calls(source, "util.js")

        assert len(calls) == 0


class TestFixtureInventoryService:
    def test_fixture_inventory_service(self) -> None:
        fixture_path = (
            pathlib.Path(__file__).parent
            / "fixtures"
            / "toy_microservices"
            / "inventory-service"
            / "index.js"
        )
        source = fixture_path.read_bytes()

        server_extractor = JavaScriptServerExtractor()
        endpoints = server_extractor.extract_endpoints(source, str(fixture_path))

        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/inventory"

        client_extractor = JavaScriptClientExtractor()
        calls = client_extractor.extract_calls(source, str(fixture_path))

        assert len(calls) == 0


class TestTypeScriptExtractors:
    def test_typescript_server_extractor_exists(self) -> None:
        extractor = TypeScriptServerExtractor()
        assert extractor.language == Language.TYPESCRIPT

    def test_typescript_client_extractor_exists(self) -> None:
        extractor = TypeScriptClientExtractor()
        assert extractor.language == Language.TYPESCRIPT

    def test_typescript_server_extracts_endpoints(self) -> None:
        source = b'''
const app = express();
app.get('/health', (req, res) => {
    res.json({ status: 'ok' });
});
'''
        extractor = TypeScriptServerExtractor()
        endpoints = extractor.extract_endpoints(source, "app.ts")

        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/health"

    def test_typescript_client_extracts_calls(self) -> None:
        source = b'''
const response = await fetch('http://auth-service/verify');
'''
        extractor = TypeScriptClientExtractor()
        calls = extractor.extract_calls(source, "client.ts")

        assert len(calls) == 1
        assert calls[0].target == "http://auth-service/verify"
