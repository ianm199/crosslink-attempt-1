"""Tests for the C# server and client extractors."""

import pathlib

from crosslink.extractors.csharp import CSharpClientExtractor, CSharpServerExtractor
from crosslink.models import CallType, HttpMethod


class TestCSharpServerExtractor:
    def setup_method(self) -> None:
        self.extractor = CSharpServerExtractor()

    def test_aspnet_httpget(self) -> None:
        source = b"""
[ApiController]
[Route("api/cart")]
public class CartController : ControllerBase
{
    [HttpGet]
    public IActionResult GetCart() { }
}
"""
        endpoints = self.extractor.extract_endpoints(source, "CartController.cs")
        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/api/cart"
        assert endpoints[0].source_file == "CartController.cs"

    def test_aspnet_httppost(self) -> None:
        source = b"""
[ApiController]
[Route("api/cart")]
public class CartController : ControllerBase
{
    [HttpPost("items")]
    public IActionResult AddItem([FromBody] CartItem item) { }
}
"""
        endpoints = self.extractor.extract_endpoints(source, "CartController.cs")
        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.POST
        assert endpoints[0].route == "/api/cart/items"

    def test_aspnet_route_prefix(self) -> None:
        source = b"""
[ApiController]
[Route("api/products")]
public class ProductsController : ControllerBase
{
    [HttpGet]
    public IActionResult List() { }

    [HttpGet("{id}")]
    public IActionResult GetById(int id) { }
}
"""
        endpoints = self.extractor.extract_endpoints(source, "ProductsController.cs")
        assert len(endpoints) == 2
        assert endpoints[0].route == "/api/products"
        assert endpoints[1].route == "/api/products/{id}"

    def test_controller_placeholder(self) -> None:
        source = b"""
[ApiController]
[Route("[controller]")]
public class AuthController : ControllerBase
{
    [HttpGet("validate")]
    public IActionResult Validate() { }
}
"""
        endpoints = self.extractor.extract_endpoints(source, "AuthController.cs")
        assert len(endpoints) == 1
        assert endpoints[0].route == "/auth/validate"

    def test_httpdelete(self) -> None:
        source = b"""
[ApiController]
[Route("api/cart")]
public class CartController : ControllerBase
{
    [HttpDelete("{itemId}")]
    public IActionResult RemoveItem(int itemId) { }
}
"""
        endpoints = self.extractor.extract_endpoints(source, "CartController.cs")
        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.DELETE
        assert endpoints[0].route == "/api/cart/{itemId}"

    def test_grpc_base_class(self) -> None:
        source = b"""
public class CartService : Cart.CartBase
{
    public override Task<Empty> AddItem(AddItemRequest request, ServerCallContext context)
    {
        return Task.FromResult(new Empty());
    }

    public override Task<Cart> GetCart(GetCartRequest request, ServerCallContext context)
    {
        return Task.FromResult(new Cart());
    }
}
"""
        endpoints = self.extractor.extract_endpoints(source, "CartService.cs")
        assert len(endpoints) == 2
        assert endpoints[0].route == "/Cart/AddItem"
        assert endpoints[0].proto_service == "Cart"
        assert endpoints[0].proto_method == "AddItem"
        assert endpoints[1].route == "/Cart/GetCart"
        assert endpoints[1].proto_service == "Cart"
        assert endpoints[1].proto_method == "GetCart"

    def test_no_false_positives(self) -> None:
        source = b"""
public class HelperService
{
    public void DoWork()
    {
        Console.WriteLine("Hello");
    }
}
"""
        endpoints = self.extractor.extract_endpoints(source, "HelperService.cs")
        assert len(endpoints) == 0

    def test_fixture_auth_service(self, toy_microservices_path: pathlib.Path) -> None:
        fixture = toy_microservices_path / "auth-service" / "Controllers" / "AuthController.cs"
        source = fixture.read_bytes()
        endpoints = self.extractor.extract_endpoints(source, str(fixture))
        assert len(endpoints) == 1
        assert endpoints[0].method == HttpMethod.GET
        assert endpoints[0].route == "/auth/validate"


class TestCSharpClientExtractor:
    def setup_method(self) -> None:
        self.extractor = CSharpClientExtractor()

    def test_httpclient_getasync(self) -> None:
        source = b"""
var client = new HttpClient();
var response = await client.GetAsync("http://product-service/api/products");
"""
        calls = self.extractor.extract_calls(source, "Startup.cs")
        assert len(calls) == 1
        assert calls[0].target == "product-service"
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.GET

    def test_httpclient_postasync(self) -> None:
        source = b"""
await client.PostAsync("http://cart-service/api/cart", content);
"""
        calls = self.extractor.extract_calls(source, "Startup.cs")
        assert len(calls) == 1
        assert calls[0].target == "cart-service"
        assert calls[0].call_type == CallType.HTTP
        assert calls[0].http_method == HttpMethod.POST

    def test_grpc_client_calls(self) -> None:
        source = b"""
var channel = GrpcChannel.ForAddress("http://product-service:3550");
var grpcClient = new ProductCatalog.ProductCatalogClient(channel);
"""
        calls = self.extractor.extract_calls(source, "Startup.cs")
        assert len(calls) == 2

        channel_call = next(c for c in calls if c.target == "product-service")
        assert channel_call.call_type == CallType.GRPC

        client_call = next(c for c in calls if c.target == "ProductCatalog")
        assert client_call.call_type == CallType.GRPC
        assert client_call.proto_service == "ProductCatalog"

    def test_no_false_positives(self) -> None:
        source = b"""
public class HelperService
{
    public void DoWork()
    {
        Console.WriteLine("Hello");
    }
}
"""
        calls = self.extractor.extract_calls(source, "HelperService.cs")
        assert len(calls) == 0
