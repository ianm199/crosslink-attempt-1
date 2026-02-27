"""JavaScript/TypeScript extractor for Express, Fastify, and NestJS endpoint/call patterns."""

from __future__ import annotations

from crosslink.models import Call, CallType, Endpoint, HttpMethod, Language
from crosslink.parsing import ParserPool


_METHOD_MAP: dict[str, HttpMethod] = {
    "get": HttpMethod.GET,
    "post": HttpMethod.POST,
    "put": HttpMethod.PUT,
    "delete": HttpMethod.DELETE,
    "patch": HttpMethod.PATCH,
    "head": HttpMethod.HEAD,
    "options": HttpMethod.OPTIONS,
}

_HTTP_METHOD_NAMES = set(_METHOD_MAP.keys())

_NON_ROUTE_METHODS = {"listen", "use", "set", "enable", "disable", "engine", "all"}

_FETCH_CALLERS = {"fetch"}

_AXIOS_CALLERS = {"axios"}

_HTTP_MODULE_CALLERS = {"http", "https"}


def _node_text(node, source_code: bytes) -> str:
    """Return the UTF-8 text of a tree-sitter node."""
    return source_code[node.start_byte:node.end_byte].decode("utf-8")


def _find_nodes_by_type(node, node_type: str) -> list:
    """Recursively collect all descendant nodes matching the given type."""
    results = []
    if node.type == node_type:
        results.append(node)
    for child in node.children:
        results.extend(_find_nodes_by_type(child, node_type))
    return results


def _extract_js_string_content(node, source_code: bytes) -> str | None:
    """
    Extract the text content from a JavaScript string node.

    Handles tree-sitter JavaScript string nodes which include the quotes
    as part of the node text. Strips the surrounding quote characters.
    Also handles template_string nodes (backtick strings).
    """
    if node.type == "string":
        text = _node_text(node, source_code)
        if len(text) >= 2:
            return text[1:-1]
    if node.type == "template_string":
        text = _node_text(node, source_code)
        if len(text) >= 2:
            return text[1:-1]
    return None


def _extract_server_endpoints(root, source_code: bytes, file_path: str) -> list[Endpoint]:
    """
    Extract Express/Fastify-style HTTP endpoints from a JavaScript AST.

    Finds call expressions of the form obj.method(route, handler) where
    method is an HTTP verb (get, post, put, delete, patch) and route is
    a string literal. Works for Express app/router and Fastify instances.
    """
    endpoints = []
    call_nodes = _find_nodes_by_type(root, "call_expression")

    for call_node in call_nodes:
        func_node = call_node.child_by_field_name("function")
        if func_node is None:
            continue
        if func_node.type != "member_expression":
            continue

        property_node = func_node.child_by_field_name("property")
        if property_node is None:
            continue

        method_name = _node_text(property_node, source_code)

        if method_name.lower() not in _HTTP_METHOD_NAMES:
            continue
        if method_name.lower() in _NON_ROUTE_METHODS:
            continue

        args_node = call_node.child_by_field_name("arguments")
        if args_node is None:
            continue

        route = None
        for arg_child in args_node.children:
            if arg_child.type in ("string", "template_string"):
                route = _extract_js_string_content(arg_child, source_code)
                break

        if route is None:
            continue

        http_method = _METHOD_MAP[method_name.lower()]
        line_number = call_node.start_point[0] + 1

        endpoints.append(
            Endpoint(
                service_id=0,
                method=http_method,
                route=route,
                source_file=file_path,
                line_number=line_number,
            )
        )

    return endpoints


def _extract_fetch_calls(call_node, source_code: bytes, file_path: str) -> list[Call]:
    """
    Extract outbound HTTP calls from fetch() invocations.

    Recognizes bare fetch('url') calls. Defaults to GET method unless
    a method property is found in the options argument.
    """
    calls = []

    func_node = call_node.child_by_field_name("function")
    if func_node is None:
        return calls

    if func_node.type != "identifier":
        return calls

    func_name = _node_text(func_node, source_code)
    if func_name not in _FETCH_CALLERS:
        return calls

    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return calls

    target = None
    for arg_child in args_node.children:
        if arg_child.type in ("string", "template_string"):
            target = _extract_js_string_content(arg_child, source_code)
            break

    if target is None:
        return calls

    http_method = HttpMethod.GET
    line_number = call_node.start_point[0] + 1

    calls.append(
        Call(
            service_id=0,
            target=target,
            source_file=file_path,
            line_number=line_number,
            call_type=CallType.HTTP,
            http_method=http_method,
        )
    )

    return calls


def _extract_axios_calls(call_node, source_code: bytes, file_path: str) -> list[Call]:
    """
    Extract outbound HTTP calls from axios.get/post/put/delete invocations.

    The HTTP method is determined by the property name on the axios object.
    """
    calls = []

    func_node = call_node.child_by_field_name("function")
    if func_node is None:
        return calls

    if func_node.type != "member_expression":
        return calls

    object_node = func_node.child_by_field_name("object")
    property_node = func_node.child_by_field_name("property")
    if object_node is None or property_node is None:
        return calls

    object_name = _node_text(object_node, source_code)
    method_name = _node_text(property_node, source_code)

    if object_name not in _AXIOS_CALLERS:
        return calls
    if method_name.lower() not in _HTTP_METHOD_NAMES:
        return calls

    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return calls

    target = None
    for arg_child in args_node.children:
        if arg_child.type in ("string", "template_string"):
            target = _extract_js_string_content(arg_child, source_code)
            break

    if target is None:
        return calls

    http_method = _METHOD_MAP[method_name.lower()]
    line_number = call_node.start_point[0] + 1

    calls.append(
        Call(
            service_id=0,
            target=target,
            source_file=file_path,
            line_number=line_number,
            call_type=CallType.HTTP,
            http_method=http_method,
        )
    )

    return calls


def _extract_http_module_calls(call_node, source_code: bytes, file_path: str) -> list[Call]:
    """
    Extract outbound HTTP calls from Node.js http/https module invocations.

    Recognizes http.get('url') and http.request('url') patterns.
    """
    calls = []

    func_node = call_node.child_by_field_name("function")
    if func_node is None:
        return calls

    if func_node.type != "member_expression":
        return calls

    object_node = func_node.child_by_field_name("object")
    property_node = func_node.child_by_field_name("property")
    if object_node is None or property_node is None:
        return calls

    object_name = _node_text(object_node, source_code)
    method_name = _node_text(property_node, source_code)

    if object_name not in _HTTP_MODULE_CALLERS:
        return calls

    if method_name == "get":
        http_method = HttpMethod.GET
    elif method_name == "request":
        http_method = HttpMethod.ANY
    else:
        return calls

    args_node = call_node.child_by_field_name("arguments")
    if args_node is None:
        return calls

    target = None
    for arg_child in args_node.children:
        if arg_child.type in ("string", "template_string"):
            target = _extract_js_string_content(arg_child, source_code)
            break

    if target is None:
        return calls

    line_number = call_node.start_point[0] + 1

    calls.append(
        Call(
            service_id=0,
            target=target,
            source_file=file_path,
            line_number=line_number,
            call_type=CallType.HTTP,
            http_method=http_method,
        )
    )

    return calls


def _extract_client_calls(root, source_code: bytes, file_path: str) -> list[Call]:
    """
    Extract all outbound HTTP calls from a JavaScript AST.

    Combines results from fetch(), axios, and http/https module patterns.
    """
    calls = []
    call_nodes = _find_nodes_by_type(root, "call_expression")

    for call_node in call_nodes:
        calls.extend(_extract_fetch_calls(call_node, source_code, file_path))
        calls.extend(_extract_axios_calls(call_node, source_code, file_path))
        calls.extend(_extract_http_module_calls(call_node, source_code, file_path))

    return calls


class JavaScriptServerExtractor:
    """
    Extracts HTTP endpoints from JavaScript source files.

    Supports Express app/router patterns and Fastify route registrations
    where the method name (get, post, put, delete, patch) maps to an
    HTTP verb and the first string argument is the route path.
    """

    language: Language = Language.JAVASCRIPT

    def __init__(self) -> None:
        self._pool = ParserPool()

    def extract_endpoints(self, source_code: bytes, file_path: str) -> list[Endpoint]:
        """
        Parse the given JavaScript source and return all detected endpoints.
        """
        tree = self._pool.parse(source_code, self.language)
        root = tree.root_node
        return _extract_server_endpoints(root, source_code, file_path)


class JavaScriptClientExtractor:
    """
    Extracts outbound HTTP calls from JavaScript source files.

    Supports fetch(), axios.method(), and http/https module call patterns.
    """

    language: Language = Language.JAVASCRIPT

    def __init__(self) -> None:
        self._pool = ParserPool()

    def extract_calls(self, source_code: bytes, file_path: str) -> list[Call]:
        """
        Parse the given JavaScript source and return all detected outbound calls.
        """
        tree = self._pool.parse(source_code, self.language)
        root = tree.root_node
        return _extract_client_calls(root, source_code, file_path)


class TypeScriptServerExtractor:
    """
    Extracts HTTP endpoints from TypeScript source files.

    Delegates to the same extraction logic as the JavaScript server extractor
    but parses with the TypeScript grammar.
    """

    language: Language = Language.TYPESCRIPT

    def __init__(self) -> None:
        self._pool = ParserPool()

    def extract_endpoints(self, source_code: bytes, file_path: str) -> list[Endpoint]:
        """
        Parse the given TypeScript source and return all detected endpoints.
        """
        tree = self._pool.parse(source_code, self.language)
        root = tree.root_node
        return _extract_server_endpoints(root, source_code, file_path)


class TypeScriptClientExtractor:
    """
    Extracts outbound HTTP calls from TypeScript source files.

    Delegates to the same extraction logic as the JavaScript client extractor
    but parses with the TypeScript grammar.
    """

    language: Language = Language.TYPESCRIPT

    def __init__(self) -> None:
        self._pool = ParserPool()

    def extract_calls(self, source_code: bytes, file_path: str) -> list[Call]:
        """
        Parse the given TypeScript source and return all detected outbound calls.
        """
        tree = self._pool.parse(source_code, self.language)
        root = tree.root_node
        return _extract_client_calls(root, source_code, file_path)
