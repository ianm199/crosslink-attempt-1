"""C# extractor for ASP.NET Core endpoint/call patterns."""

from __future__ import annotations

import re

from tree_sitter import Node

from crosslink.models import Call, CallType, Endpoint, HttpMethod, Language
from crosslink.parsing import ParserPool

_HTTP_ATTR_TO_METHOD: dict[str, HttpMethod] = {
    "HttpGet": HttpMethod.GET,
    "HttpPost": HttpMethod.POST,
    "HttpPut": HttpMethod.PUT,
    "HttpDelete": HttpMethod.DELETE,
    "HttpPatch": HttpMethod.PATCH,
}

_HTTPCLIENT_METHOD_MAP: dict[str, HttpMethod] = {
    "GetAsync": HttpMethod.GET,
    "PostAsync": HttpMethod.POST,
    "PutAsync": HttpMethod.PUT,
    "DeleteAsync": HttpMethod.DELETE,
    "PatchAsync": HttpMethod.PATCH,
    "SendAsync": HttpMethod.ANY,
}

_pool = ParserPool()


def _get_attribute_name(attr_node: Node) -> str:
    """
    Return the identifier name from an attribute node.

    The first child of type 'identifier' in an attribute node holds the name
    (e.g. "HttpGet", "Route", "ApiController").
    """
    for child in attr_node.children:
        if child.type == "identifier":
            return child.text.decode("utf-8")
    return ""


def _get_attribute_first_string_arg(attr_node: Node) -> str:
    """
    Extract the first string literal argument from an attribute node.

    Returns the string content (without quotes), or empty string if no
    string argument is present.
    """
    for child in attr_node.children:
        if child.type == "attribute_argument_list":
            for arg in child.children:
                if arg.type == "attribute_argument":
                    for arg_child in arg.children:
                        if arg_child.type == "string_literal":
                            for sc in arg_child.children:
                                if sc.type == "string_literal_content":
                                    return sc.text.decode("utf-8")
    return ""


def _get_class_attributes(class_node: Node) -> list[Node]:
    """Return all attribute nodes directly on a class declaration."""
    attrs = []
    for child in class_node.children:
        if child.type == "attribute_list":
            for inner in child.children:
                if inner.type == "attribute":
                    attrs.append(inner)
    return attrs


def _get_class_name(class_node: Node) -> str:
    """Return the class identifier name from a class_declaration node."""
    for child in class_node.children:
        if child.type == "identifier":
            return child.text.decode("utf-8")
    return ""


def _get_base_class_text(class_node: Node) -> str:
    """
    Return the full text of the base class from a class_declaration node.

    Looks at the base_list child and returns the text of the first type
    reference (could be a simple identifier or a qualified_name like
    Cart.CartBase).
    """
    for child in class_node.children:
        if child.type == "base_list":
            for base_child in child.children:
                if base_child.type in ("identifier", "qualified_name"):
                    return base_child.text.decode("utf-8")
    return ""


def _is_controller_class(class_node: Node) -> bool:
    """
    Determine if a class_declaration is an ASP.NET controller.

    A class is a controller if it has an [ApiController] attribute or
    inherits from ControllerBase or Controller.
    """
    attrs = _get_class_attributes(class_node)
    for attr in attrs:
        if _get_attribute_name(attr) == "ApiController":
            return True

    base_text = _get_base_class_text(class_node)
    return base_text in ("ControllerBase", "Controller")


def _is_grpc_base_class(base_text: str) -> bool:
    """
    Determine if a base class name looks like a gRPC generated base class.

    gRPC C# base classes follow the pattern ServiceName.ServiceNameBase
    (e.g. Cart.CartBase, ProductCatalog.ProductCatalogBase).
    """
    return base_text.endswith("Base") and "." in base_text


def _extract_controller_prefix(class_node: Node) -> str:
    """
    Extract the route prefix from a class-level [Route] attribute.

    Handles the [controller] placeholder by substituting the controller
    class name (minus "Controller" suffix, lowercased).
    """
    class_name = _get_class_name(class_node)
    attrs = _get_class_attributes(class_node)

    for attr in attrs:
        if _get_attribute_name(attr) == "Route":
            route_arg = _get_attribute_first_string_arg(attr)
            if "[controller]" in route_arg:
                controller_short = class_name
                if controller_short.endswith("Controller"):
                    controller_short = controller_short[: -len("Controller")]
                route_arg = route_arg.replace(
                    "[controller]", controller_short.lower()
                )
            return route_arg

    return ""


def _get_method_name(method_node: Node) -> str:
    """
    Return the method name identifier from a method_declaration node.

    In tree-sitter C#, identifiers appear as direct children. The method
    name is the last identifier before the parameter_list.
    """
    last_ident = ""
    for child in method_node.children:
        if child.type == "identifier":
            last_ident = child.text.decode("utf-8")
        if child.type == "parameter_list":
            break
    return last_ident


def _has_override_modifier(method_node: Node) -> bool:
    """Return True if the method has an 'override' modifier."""
    for child in method_node.children:
        if child.type == "modifier":
            for mod_child in child.children:
                if mod_child.type == "override":
                    return True
    return False


def _normalize_route(prefix: str, suffix: str) -> str:
    """
    Combine a class-level route prefix and method-level route suffix.

    Ensures a single leading slash and proper joining with '/'.
    """
    prefix = prefix.strip("/")
    suffix = suffix.strip("/")

    if prefix and suffix:
        combined = f"{prefix}/{suffix}"
    elif prefix:
        combined = prefix
    elif suffix:
        combined = suffix
    else:
        combined = ""

    return f"/{combined}"


def _find_all_classes(node: Node) -> list[Node]:
    """Recursively find all class_declaration nodes in the tree."""
    results = []
    if node.type == "class_declaration":
        results.append(node)
    for child in node.children:
        results.extend(_find_all_classes(child))
    return results


def _find_all_invocations(node: Node) -> list[Node]:
    """Recursively find all invocation_expression nodes in the tree."""
    results = []
    if node.type == "invocation_expression":
        results.append(node)
    for child in node.children:
        results.extend(_find_all_invocations(child))
    return results


def _find_all_object_creations(node: Node) -> list[Node]:
    """Recursively find all object_creation_expression nodes in the tree."""
    results = []
    if node.type == "object_creation_expression":
        results.append(node)
    for child in node.children:
        results.extend(_find_all_object_creations(child))
    return results


def _extract_first_string_arg(invocation_node: Node) -> str:
    """
    Extract the first string literal argument from an invocation_expression.

    Returns the string content (without quotes), or empty string if no
    string argument is found.
    """
    for child in invocation_node.children:
        if child.type == "argument_list":
            for arg in child.children:
                if arg.type == "argument":
                    for arg_child in arg.children:
                        if arg_child.type == "string_literal":
                            for sc in arg_child.children:
                                if sc.type == "string_literal_content":
                                    return sc.text.decode("utf-8")
    return ""


def _extract_grpc_service_name(base_text: str) -> str:
    """
    Extract the gRPC service name from a base class like "Cart.CartBase".

    Returns the portion before the dot (e.g. "Cart").
    """
    parts = base_text.split(".")
    return parts[0]


def _extract_target_from_url(url: str) -> str:
    """
    Extract the service hostname from an HTTP URL string.

    Given "http://product-service/api/products", returns "product-service".
    Given "http://cart-service:3550", returns "cart-service".
    """
    match = re.match(r"https?://([^/:]+)", url)
    if match:
        return match.group(1)
    return url


class CSharpServerExtractor:
    """
    Extracts HTTP endpoints from ASP.NET Core controllers and gRPC service
    implementations in C# source files.
    """

    language = Language.CSHARP

    def extract_endpoints(
        self, source_code: bytes, file_path: str
    ) -> list[Endpoint]:
        """
        Parse C# source and extract HTTP endpoints from ASP.NET Core controller
        classes and gRPC service base class overrides.
        """
        tree = _pool.parse(source_code, Language.CSHARP)
        endpoints: list[Endpoint] = []
        classes = _find_all_classes(tree.root_node)

        for class_node in classes:
            if _is_controller_class(class_node):
                endpoints.extend(
                    self._extract_aspnet_endpoints(class_node, file_path)
                )

            base_text = _get_base_class_text(class_node)
            if _is_grpc_base_class(base_text):
                endpoints.extend(
                    self._extract_grpc_endpoints(class_node, base_text, file_path)
                )

        return endpoints

    def _extract_aspnet_endpoints(
        self, class_node: Node, file_path: str
    ) -> list[Endpoint]:
        """
        Extract endpoints from an ASP.NET Core controller class.

        Walks the class body for method_declarations bearing HTTP method
        attributes ([HttpGet], [HttpPost], etc.) and combines them with the
        class-level [Route] prefix.
        """
        prefix = _extract_controller_prefix(class_node)
        endpoints: list[Endpoint] = []

        for child in class_node.children:
            if child.type == "declaration_list":
                for member in child.children:
                    if member.type == "method_declaration":
                        ep = self._extract_method_endpoint(
                            member, prefix, file_path
                        )
                        if ep is not None:
                            endpoints.append(ep)

        return endpoints

    def _extract_method_endpoint(
        self, method_node: Node, prefix: str, file_path: str
    ) -> Endpoint | None:
        """
        Extract an endpoint from a single method_declaration node if it has
        an HTTP method attribute.
        """
        for child in method_node.children:
            if child.type == "attribute_list":
                for inner in child.children:
                    if inner.type == "attribute":
                        attr_name = _get_attribute_name(inner)
                        if attr_name in _HTTP_ATTR_TO_METHOD:
                            method_route = _get_attribute_first_string_arg(inner)
                            route = _normalize_route(prefix, method_route)
                            return Endpoint(
                                service_id=0,
                                method=_HTTP_ATTR_TO_METHOD[attr_name],
                                route=route,
                                source_file=file_path,
                                line_number=method_node.start_point[0] + 1,
                            )
        return None

    def _extract_grpc_endpoints(
        self, class_node: Node, base_text: str, file_path: str
    ) -> list[Endpoint]:
        """
        Extract gRPC endpoints from a class that inherits from a gRPC
        generated base class (e.g. Cart.CartBase).

        Override methods with a ServerCallContext parameter are treated as
        gRPC method implementations.
        """
        service_name = _extract_grpc_service_name(base_text)
        endpoints: list[Endpoint] = []

        for child in class_node.children:
            if child.type == "declaration_list":
                for member in child.children:
                    if member.type == "method_declaration":
                        if _has_override_modifier(member):
                            method_name = _get_method_name(member)
                            endpoints.append(
                                Endpoint(
                                    service_id=0,
                                    method=HttpMethod.ANY,
                                    route=f"/{service_name}/{method_name}",
                                    source_file=file_path,
                                    line_number=member.start_point[0] + 1,
                                    proto_service=service_name,
                                    proto_method=method_name,
                                )
                            )

        return endpoints


class CSharpClientExtractor:
    """
    Extracts outbound HTTP and gRPC calls from C# source files.

    Detects HttpClient method invocations (GetAsync, PostAsync, etc.)
    and gRPC client patterns (GrpcChannel.ForAddress, *Client constructor).
    """

    language = Language.CSHARP

    def extract_calls(
        self, source_code: bytes, file_path: str
    ) -> list[Call]:
        """
        Parse C# source and extract outbound HTTP/gRPC calls.
        """
        tree = _pool.parse(source_code, Language.CSHARP)
        calls: list[Call] = []

        invocations = _find_all_invocations(tree.root_node)
        for inv in invocations:
            http_call = self._try_extract_httpclient_call(inv, file_path)
            if http_call is not None:
                calls.append(http_call)

            grpc_call = self._try_extract_grpc_channel_call(inv, file_path)
            if grpc_call is not None:
                calls.append(grpc_call)

        object_creations = _find_all_object_creations(tree.root_node)
        for oc in object_creations:
            grpc_client = self._try_extract_grpc_client_creation(oc, file_path)
            if grpc_client is not None:
                calls.append(grpc_client)

        return calls

    def _try_extract_httpclient_call(
        self, inv_node: Node, file_path: str
    ) -> Call | None:
        """
        Check if an invocation_expression is an HttpClient method call
        (GetAsync, PostAsync, etc.) and extract the target URL.
        """
        for child in inv_node.children:
            if child.type == "member_access_expression":
                method_ident = None
                for mac in child.children:
                    if mac.type == "identifier":
                        method_ident = mac.text.decode("utf-8")
                if method_ident in _HTTPCLIENT_METHOD_MAP:
                    url = _extract_first_string_arg(inv_node)
                    if url:
                        target = _extract_target_from_url(url)
                        return Call(
                            service_id=0,
                            target=target,
                            source_file=file_path,
                            line_number=inv_node.start_point[0] + 1,
                            call_type=CallType.HTTP,
                            http_method=_HTTPCLIENT_METHOD_MAP[method_ident],
                        )
        return None

    def _try_extract_grpc_channel_call(
        self, inv_node: Node, file_path: str
    ) -> Call | None:
        """
        Check if an invocation_expression is a GrpcChannel.ForAddress call
        and extract the target service from the URL argument.
        """
        for child in inv_node.children:
            if child.type == "member_access_expression":
                parts = []
                for mac in child.children:
                    if mac.type == "identifier":
                        parts.append(mac.text.decode("utf-8"))
                if len(parts) == 2 and parts[0] == "GrpcChannel" and parts[1] == "ForAddress":
                    url = _extract_first_string_arg(inv_node)
                    if url:
                        target = _extract_target_from_url(url)
                        return Call(
                            service_id=0,
                            target=target,
                            source_file=file_path,
                            line_number=inv_node.start_point[0] + 1,
                            call_type=CallType.GRPC,
                        )
        return None

    def _try_extract_grpc_client_creation(
        self, oc_node: Node, file_path: str
    ) -> Call | None:
        """
        Check if an object_creation_expression is creating a gRPC client
        (e.g. new ProductCatalog.ProductCatalogClient(channel)).

        Extracts the service name from the qualified type name.
        """
        for child in oc_node.children:
            if child.type == "qualified_name":
                text = child.text.decode("utf-8")
                if text.endswith("Client"):
                    parts = text.split(".")
                    if len(parts) == 2:
                        service_name = parts[0]
                        return Call(
                            service_id=0,
                            target=service_name,
                            source_file=file_path,
                            line_number=oc_node.start_point[0] + 1,
                            call_type=CallType.GRPC,
                            proto_service=service_name,
                        )
        return None
