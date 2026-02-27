"""Python extractor for Flask, FastAPI, Django, and gRPC endpoint/call patterns."""

from __future__ import annotations

from crosslink.models import Call, CallType, Endpoint, HttpMethod, Language
from crosslink.parsing import ParserPool

_HTTP_METHOD_NAMES = {"get", "post", "put", "delete", "patch", "head", "options"}

_METHOD_MAP: dict[str, HttpMethod] = {
    "get": HttpMethod.GET,
    "post": HttpMethod.POST,
    "put": HttpMethod.PUT,
    "delete": HttpMethod.DELETE,
    "patch": HttpMethod.PATCH,
    "head": HttpMethod.HEAD,
    "options": HttpMethod.OPTIONS,
}

_HTTP_CLIENT_MODULES = {"requests", "httpx"}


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


def _extract_string_content(node, source_code: bytes) -> str | None:
    """
    Extract the text content from a string node.

    Handles tree-sitter's string nodes which contain string_start,
    string_content, and string_end children.
    """
    if node.type == "string":
        for child in node.children:
            if child.type == "string_content":
                return _node_text(child, source_code)
    return None


def _extract_flask_endpoints(
    decorated_def, source_code: bytes, file_path: str
) -> list[Endpoint]:
    """
    Extract Flask-style endpoints from a decorated function definition.

    Recognizes @app.route("/path", methods=["GET", "POST"]) and
    @blueprint.route("/path", methods=["GET"]) patterns.
    """
    endpoints = []
    decorator = None
    func_def = None

    for child in decorated_def.children:
        if child.type == "decorator":
            decorator = child
        if child.type == "function_definition":
            func_def = child

    if decorator is None or func_def is None:
        return endpoints

    call_nodes = _find_nodes_by_type(decorator, "call")
    if not call_nodes:
        return endpoints

    call_node = call_nodes[0]
    func_node = call_node.child_by_field_name("function")
    if func_node is None:
        return endpoints

    if func_node.type != "attribute":
        return endpoints

    attr_name = None
    for child in func_node.children:
        if child.type == "identifier":
            attr_name = _node_text(child, source_code)
    if attr_name != "route":
        return endpoints

    args = call_node.child_by_field_name("arguments")
    if args is None:
        return endpoints

    route = None
    methods: list[str] = []

    for child in args.children:
        if child.type == "string" and route is None:
            route = _extract_string_content(child, source_code)
        if child.type == "keyword_argument":
            kw_name = None
            kw_value = None
            for kw_child in child.children:
                if kw_child.type == "identifier":
                    kw_name = _node_text(kw_child, source_code)
                if kw_child.type == "list":
                    kw_value = kw_child
            if kw_name == "methods" and kw_value is not None:
                for item in kw_value.children:
                    if item.type == "string":
                        content = _extract_string_content(item, source_code)
                        if content is not None:
                            methods.append(content.upper())

    if route is None:
        return endpoints

    if not methods:
        methods = ["GET"]

    line_number = func_def.start_point[0] + 1

    for method_str in methods:
        http_method = _METHOD_MAP.get(method_str.lower(), HttpMethod.ANY)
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


def _extract_fastapi_endpoints(
    decorated_def, source_code: bytes, file_path: str
) -> list[Endpoint]:
    """
    Extract FastAPI-style endpoints from a decorated function definition.

    Recognizes @app.get("/path"), @router.post("/path"), etc. where the
    attribute name is an HTTP method.
    """
    endpoints = []
    decorator = None
    func_def = None

    for child in decorated_def.children:
        if child.type == "decorator":
            decorator = child
        if child.type == "function_definition":
            func_def = child

    if decorator is None or func_def is None:
        return endpoints

    call_nodes = _find_nodes_by_type(decorator, "call")
    if not call_nodes:
        return endpoints

    call_node = call_nodes[0]
    func_node = call_node.child_by_field_name("function")
    if func_node is None:
        return endpoints

    if func_node.type != "attribute":
        return endpoints

    attr_name = None
    for child in func_node.children:
        if child.type == "identifier":
            attr_name = _node_text(child, source_code)

    if attr_name is None or attr_name.lower() not in _HTTP_METHOD_NAMES:
        return endpoints

    http_method = _METHOD_MAP[attr_name.lower()]

    args = call_node.child_by_field_name("arguments")
    if args is None:
        return endpoints

    route = None
    for child in args.children:
        if child.type == "string":
            route = _extract_string_content(child, source_code)
            break

    if route is None:
        return endpoints

    line_number = func_def.start_point[0] + 1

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


def _extract_grpc_servicer_endpoints(
    class_def, source_code: bytes, file_path: str
) -> list[Endpoint]:
    """
    Extract gRPC servicer endpoints from a class definition.

    Identifies classes that inherit from *_pb2_grpc.*Servicer or whose
    class name ends in 'Servicer'. Each method (except dunder methods)
    becomes an endpoint with proto_service and proto_method set.
    """
    endpoints = []

    class_name = None
    superclass_text = None
    block = None

    for child in class_def.children:
        if child.type == "identifier":
            class_name = _node_text(child, source_code)
        if child.type == "argument_list":
            for arg_child in child.children:
                if arg_child.type == "attribute":
                    superclass_text = _node_text(arg_child, source_code)
        if child.type == "block":
            block = child

    if class_name is None or block is None:
        return endpoints

    is_grpc_servicer = False
    if superclass_text is not None and "Servicer" in superclass_text:
        is_grpc_servicer = True
    elif class_name.endswith("Servicer"):
        is_grpc_servicer = True

    if not is_grpc_servicer:
        return endpoints

    service_name = class_name
    if service_name.endswith("Servicer"):
        service_name = service_name[: -len("Servicer")]

    for child in block.children:
        if child.type != "function_definition":
            continue

        method_name = None
        for fc in child.children:
            if fc.type == "identifier":
                method_name = _node_text(fc, source_code)
                break

        if method_name is None or method_name.startswith("_"):
            continue

        line_number = child.start_point[0] + 1
        endpoints.append(
            Endpoint(
                service_id=0,
                method=HttpMethod.POST,
                route=f"/{service_name}/{method_name}",
                source_file=file_path,
                line_number=line_number,
                proto_service=service_name,
                proto_method=method_name,
            )
        )

    return endpoints


def _extract_django_endpoints(
    assignment_node, source_code: bytes, file_path: str
) -> list[Endpoint]:
    """
    Extract Django URL pattern endpoints from urlpatterns assignments.

    Recognizes path("route/", view_func) and re_path("pattern", view_func)
    calls within a urlpatterns list assignment.
    """
    endpoints = []

    lhs = None
    rhs = None
    for child in assignment_node.children:
        if child.type == "identifier" and lhs is None:
            lhs = _node_text(child, source_code)
        if child.type == "list":
            rhs = child

    if lhs != "urlpatterns" or rhs is None:
        return endpoints

    for child in rhs.children:
        if child.type != "call":
            continue

        func_name = None
        func_child = child.child_by_field_name("function")
        if func_child is not None and func_child.type == "identifier":
            func_name = _node_text(func_child, source_code)

        if func_name not in ("path", "re_path"):
            continue

        args = child.child_by_field_name("arguments")
        if args is None:
            continue

        route = None
        for arg_child in args.children:
            if arg_child.type == "string":
                route = _extract_string_content(arg_child, source_code)
                break

        if route is None:
            continue

        if not route.startswith("/"):
            route = "/" + route

        line_number = child.start_point[0] + 1
        endpoints.append(
            Endpoint(
                service_id=0,
                method=HttpMethod.ANY,
                route=route,
                source_file=file_path,
                line_number=line_number,
            )
        )

    return endpoints


def _extract_http_client_calls(
    call_node, source_code: bytes, file_path: str
) -> list[Call]:
    """
    Extract HTTP client calls from requests.get/post/etc and httpx.get/post/etc.

    The first string argument is captured as the target URL.
    """
    calls = []

    func_node = call_node.child_by_field_name("function")
    if func_node is None or func_node.type != "attribute":
        return calls

    identifiers = [
        child for child in func_node.children if child.type == "identifier"
    ]
    if len(identifiers) < 2:
        return calls

    module_name = _node_text(identifiers[0], source_code)
    method_name = _node_text(identifiers[1], source_code)

    if module_name not in _HTTP_CLIENT_MODULES:
        return calls
    if method_name.lower() not in _HTTP_METHOD_NAMES:
        return calls

    args = call_node.child_by_field_name("arguments")
    if args is None:
        return calls

    target = None
    for child in args.children:
        if child.type == "string":
            target = _extract_string_content(child, source_code)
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


def _dotted_name(node, source_code: bytes) -> str:
    """
    Build the full dotted name from a tree-sitter node.

    For an identifier node, returns its text directly.
    For a nested attribute chain like ``self.stub`` or ``pkg.mod.Class``,
    recursively assembles the dot-separated segments.
    """
    if node.type == "identifier":
        return _node_text(node, source_code)
    if node.type == "attribute":
        obj_child = None
        attr_child = None
        for child in node.children:
            if child.type in ("identifier", "attribute") and obj_child is None:
                obj_child = child
            elif child.type == "identifier":
                attr_child = child
        if obj_child is not None and attr_child is not None:
            return f"{_dotted_name(obj_child, source_code)}.{_node_text(attr_child, source_code)}"
    return _node_text(node, source_code)


def _extract_stub_class_name(call_node, source_code: bytes) -> str | None:
    """
    If the call node invokes a function whose name ends in ``Stub``,
    return the stub class name (e.g. ``ProductCatalogServiceStub``).

    Handles both plain identifiers (from-import style) and dotted
    attribute access (e.g. ``demo_pb2_grpc.ProductCatalogServiceStub``).
    """
    func_node = call_node.child_by_field_name("function")
    if func_node is None:
        return None

    if func_node.type == "identifier":
        name = _node_text(func_node, source_code)
        if name.endswith("Stub"):
            return name
        return None

    if func_node.type == "attribute":
        func_text = _node_text(func_node, source_code)
        if not func_text.endswith("Stub"):
            return None
        parts = func_text.split(".")
        return parts[-1]

    return None


def _extract_grpc_stub_calls(
    root, source_code: bytes, file_path: str
) -> list[Call]:
    """
    Extract gRPC stub calls by finding *Stub(channel) assignments and
    then tracking method calls on those stub variables.

    Handles plain variable names (``stub = ...``), attribute assignments
    (``self.stub = ...``), dotted module access
    (``demo_pb2_grpc.ServiceStub(ch)``), and from-import style
    (``ServiceStub(ch)``).

    Produces Call objects with call_type=GRPC and target like
    'ServiceName.MethodName'.
    """
    calls = []

    stub_vars: dict[str, str] = {}

    assignments = _find_nodes_by_type(root, "assignment")
    for assignment in assignments:
        lhs_node = None
        call_node = None
        for child in assignment.children:
            if child.type in ("identifier", "attribute") and lhs_node is None:
                lhs_node = child
            if child.type == "call":
                call_node = child

        if lhs_node is None or call_node is None:
            continue

        stub_class = _extract_stub_class_name(call_node, source_code)
        if stub_class is None:
            continue

        service_name = stub_class[: -len("Stub")]
        var_name = _dotted_name(lhs_node, source_code)
        stub_vars[var_name] = service_name

    all_calls = _find_nodes_by_type(root, "call")
    for call_node in all_calls:
        func_node = call_node.child_by_field_name("function")
        if func_node is None or func_node.type != "attribute":
            continue

        full_text = _dotted_name(func_node, source_code)
        last_dot = full_text.rfind(".")
        if last_dot < 0:
            continue

        obj_name = full_text[:last_dot]
        method_name = full_text[last_dot + 1:]

        if obj_name not in stub_vars:
            continue

        service_name = stub_vars[obj_name]
        target = f"{service_name}.{method_name}"
        line_number = call_node.start_point[0] + 1

        calls.append(
            Call(
                service_id=0,
                target=target,
                source_file=file_path,
                line_number=line_number,
                call_type=CallType.GRPC,
                proto_service=service_name,
                proto_method=method_name,
            )
        )

    return calls


class PythonServerExtractor:
    """
    Extracts HTTP and gRPC endpoints from Python source files.

    Supports Flask route decorators, FastAPI method decorators,
    Django urlpatterns, and gRPC servicer class definitions.
    """

    language: Language = Language.PYTHON

    def __init__(self) -> None:
        self._pool = ParserPool()

    def extract_endpoints(
        self, source_code: bytes, file_path: str
    ) -> list[Endpoint]:
        """
        Parse the given Python source and return all detected endpoints.
        """
        tree = self._pool.parse(source_code, Language.PYTHON)
        root = tree.root_node
        endpoints: list[Endpoint] = []

        for node in root.children:
            if node.type == "decorated_definition":
                endpoints.extend(
                    _extract_flask_endpoints(node, source_code, file_path)
                )
                endpoints.extend(
                    _extract_fastapi_endpoints(node, source_code, file_path)
                )

            if node.type == "class_definition":
                endpoints.extend(
                    _extract_grpc_servicer_endpoints(node, source_code, file_path)
                )

            if node.type == "expression_statement":
                for child in node.children:
                    if child.type == "assignment":
                        endpoints.extend(
                            _extract_django_endpoints(
                                child, source_code, file_path
                            )
                        )

        return endpoints


class PythonClientExtractor:
    """
    Extracts outbound HTTP and gRPC calls from Python source files.

    Supports requests/httpx HTTP calls and gRPC stub method invocations.
    """

    language: Language = Language.PYTHON

    def __init__(self) -> None:
        self._pool = ParserPool()

    def extract_calls(
        self, source_code: bytes, file_path: str
    ) -> list[Call]:
        """
        Parse the given Python source and return all detected outbound calls.
        """
        tree = self._pool.parse(source_code, Language.PYTHON)
        root = tree.root_node
        calls: list[Call] = []

        all_call_nodes = _find_nodes_by_type(root, "call")
        for call_node in all_call_nodes:
            calls.extend(
                _extract_http_client_calls(call_node, source_code, file_path)
            )

        calls.extend(
            _extract_grpc_stub_calls(root, source_code, file_path)
        )

        return calls
