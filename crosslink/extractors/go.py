"""Go extractor for gin, gorilla/mux, net/http, and gRPC endpoint/call patterns."""

from __future__ import annotations

import re

from crosslink.models import Call, CallType, Endpoint, HttpMethod, Language
from crosslink.parsing import ParserPool

_GIN_METHODS = {
    "GET": HttpMethod.GET,
    "POST": HttpMethod.POST,
    "PUT": HttpMethod.PUT,
    "DELETE": HttpMethod.DELETE,
    "PATCH": HttpMethod.PATCH,
    "HEAD": HttpMethod.HEAD,
    "OPTIONS": HttpMethod.OPTIONS,
    "Any": HttpMethod.ANY,
}

_HTTP_METHOD_MAP = {
    "GET": HttpMethod.GET,
    "POST": HttpMethod.POST,
    "PUT": HttpMethod.PUT,
    "DELETE": HttpMethod.DELETE,
    "PATCH": HttpMethod.PATCH,
    "HEAD": HttpMethod.HEAD,
    "OPTIONS": HttpMethod.OPTIONS,
}

_pool = ParserPool()


def _text(node) -> str:
    """Decode and return the UTF-8 text of a tree-sitter node."""
    return node.text.decode("utf-8")


def _string_literal_value(node) -> str:
    """
    Extract the unquoted string content from an interpreted_string_literal node.

    Returns the content between the quotes by finding the
    interpreted_string_literal_content child node.
    """
    for child in node.children:
        if child.type == "interpreted_string_literal_content":
            return _text(child)
    raw = _text(node)
    return raw.strip('"')


def _is_selector_call(node, receiver_name: str, method_name: str) -> bool:
    """
    Check whether a call_expression node is a call of the form receiver.method(...).

    For example, _is_selector_call(node, "http", "HandleFunc") checks for
    http.HandleFunc(...).
    """
    if node.type != "call_expression":
        return False
    fn = node.child_by_field_name("function")
    if fn is None:
        for child in node.children:
            if child.type == "selector_expression":
                fn = child
                break
    if fn is None or fn.type != "selector_expression":
        return False
    parts = [child for child in fn.children if child.type in ("identifier", "package_identifier", "field_identifier")]
    if len(parts) != 2:
        return False
    return _text(parts[0]) == receiver_name and _text(parts[1]) == method_name


def _get_selector_parts(node):
    """
    Extract (receiver_text, field_text) from a selector_expression node.

    Returns None if the node is not a selector_expression or doesn't have
    exactly two identifier-like children.
    """
    if node.type != "selector_expression":
        return None
    parts = [child for child in node.children if child.type in ("identifier", "package_identifier", "field_identifier")]
    if len(parts) != 2:
        return None
    return _text(parts[0]), _text(parts[1])


def _get_call_args(node):
    """
    Return the non-punctuation children of a call_expression's argument_list.

    Filters out parentheses and commas, returning only the actual argument nodes.
    """
    for child in node.children:
        if child.type == "argument_list":
            return [c for c in child.children if c.type not in ("(", ")", ",")]
    return []


def _walk(node):
    """
    Yield all nodes in the tree via depth-first traversal.
    """
    yield node
    for child in node.children:
        yield from _walk(child)


def _extract_register_server_info(node):
    """
    Given a call_expression like pb.RegisterFooServiceServer(srv, &fooServer{}),
    extract the service name and the struct type name of the implementation.

    Returns (service_name, struct_type) or None.
    The service_name is derived by stripping 'Register' prefix and 'Server' suffix
    from the function name (e.g., RegisterProductCatalogServiceServer -> ProductCatalogService).
    The struct_type is the type identifier from the second argument's composite literal.
    """
    fn_node = None
    for child in node.children:
        if child.type == "selector_expression":
            fn_node = child
            break
    if fn_node is None:
        return None

    field_parts = [c for c in fn_node.children if c.type == "field_identifier"]
    if not field_parts:
        return None
    func_name = _text(field_parts[0])

    match = re.match(r"Register(.+)Server$", func_name)
    if not match:
        return None
    service_name = match.group(1)

    args = _get_call_args(node)
    if len(args) < 2:
        return None

    struct_arg = args[1]
    struct_type = _find_struct_type(struct_arg)
    if struct_type is None:
        return None

    return service_name, struct_type


def _find_struct_type(node) -> str | None:
    """
    Recursively find the type_identifier in a composite literal argument.

    Handles both `&fooServer{}` (unary_expression wrapping composite_literal)
    and direct `fooServer{}` (composite_literal).
    """
    if node.type == "type_identifier":
        return _text(node)
    for child in node.children:
        result = _find_struct_type(child)
        if result is not None:
            return result
    return None


def _extract_new_client_info(node):
    """
    Given a call_expression like pb.NewProductCatalogServiceClient(conn),
    extract the service name.

    Returns the service name (e.g., "ProductCatalogService") or None.
    Derived by stripping the 'New' prefix and 'Client' suffix from the function name.
    """
    fn_node = None
    for child in node.children:
        if child.type == "selector_expression":
            fn_node = child
            break
    if fn_node is None:
        return None

    field_parts = [c for c in fn_node.children if c.type == "field_identifier"]
    if not field_parts:
        return None
    func_name = _text(field_parts[0])

    match = re.match(r"New(.+)Client$", func_name)
    if not match:
        return None
    return match.group(1)


class GoServerExtractor:
    """
    Extracts HTTP and gRPC server endpoints from Go source code.

    Supports gin, gorilla/mux, net/http, and gRPC server registration patterns.
    """

    language = Language.GO

    def extract_endpoints(self, source_code: bytes, file_path: str) -> list[Endpoint]:
        tree = _pool.parse(source_code, Language.GO)
        root = tree.root_node
        endpoints: list[Endpoint] = []

        grpc_registrations: dict[str, str] = {}

        for node in _walk(root):
            if node.type == "call_expression":
                self._check_gin_route(node, file_path, endpoints)
                self._check_gorilla_mux_route(node, file_path, endpoints)
                self._check_net_http_handle(node, file_path, endpoints)

                reg_info = _extract_register_server_info(node)
                if reg_info is not None:
                    service_name, struct_type = reg_info
                    grpc_registrations[struct_type] = service_name

        if grpc_registrations:
            self._extract_grpc_methods(root, grpc_registrations, file_path, endpoints)

        return endpoints

    def _check_gin_route(self, node, file_path: str, endpoints: list[Endpoint]) -> None:
        """
        Detect gin-style route registrations like r.GET("/path", handler).

        Matches call_expressions where the selector field_identifier is one of
        the known gin HTTP method names (GET, POST, PUT, DELETE, etc.) and the
        first argument is a string literal route path.
        """
        fn_node = None
        for child in node.children:
            if child.type == "selector_expression":
                fn_node = child
                break
        if fn_node is None:
            return

        parts = _get_selector_parts(fn_node)
        if parts is None:
            return
        _, method_name = parts

        if method_name not in _GIN_METHODS:
            return

        args = _get_call_args(node)
        if not args:
            return

        first_arg = args[0]
        if first_arg.type != "interpreted_string_literal":
            return

        route = _string_literal_value(first_arg)
        http_method = _GIN_METHODS[method_name]

        endpoints.append(Endpoint(
            service_id=0,
            method=http_method,
            route=route,
            source_file=file_path,
            line_number=node.start_point[0] + 1,
        ))

    def _check_gorilla_mux_route(self, node, file_path: str, endpoints: list[Endpoint]) -> None:
        """
        Detect gorilla/mux route registrations like r.HandleFunc("/path", handler).Methods("GET").

        The AST structure is:
            call_expression                          <- outer (.Methods("GET"))
              selector_expression
                call_expression                      <- inner (.HandleFunc("/path", handler))
                  selector_expression
                    identifier (receiver)
                    field_identifier = "HandleFunc"
                  argument_list
                field_identifier = "Methods"
              argument_list ("GET")
        """
        fn_node = None
        for child in node.children:
            if child.type == "selector_expression":
                fn_node = child
                break
        if fn_node is None:
            return

        outer_field = None
        inner_call = None
        for child in fn_node.children:
            if child.type == "field_identifier":
                outer_field = child
            if child.type == "call_expression":
                inner_call = child
        if outer_field is None or inner_call is None:
            return

        if _text(outer_field) != "Methods":
            return

        inner_fn = None
        for child in inner_call.children:
            if child.type == "selector_expression":
                inner_fn = child
                break
        if inner_fn is None:
            return

        inner_parts = _get_selector_parts(inner_fn)
        if inner_parts is None:
            return
        _, inner_method = inner_parts

        if inner_method != "HandleFunc":
            return

        inner_args = _get_call_args(inner_call)
        if not inner_args:
            return

        first_arg = inner_args[0]
        if first_arg.type != "interpreted_string_literal":
            return
        route = _string_literal_value(first_arg)

        outer_args = _get_call_args(node)
        http_method = HttpMethod.ANY
        if outer_args and outer_args[0].type == "interpreted_string_literal":
            method_str = _string_literal_value(outer_args[0])
            if method_str in _HTTP_METHOD_MAP:
                http_method = _HTTP_METHOD_MAP[method_str]

        endpoints.append(Endpoint(
            service_id=0,
            method=http_method,
            route=route,
            source_file=file_path,
            line_number=node.start_point[0] + 1,
        ))

    def _check_net_http_handle(self, node, file_path: str, endpoints: list[Endpoint]) -> None:
        """
        Detect net/http server registrations: http.HandleFunc("/path", handler)
        and http.Handle("/path", handler).

        These are identified by a selector_expression with receiver "http" and
        field "HandleFunc" or "Handle". Method defaults to ANY since net/http
        handlers respond to all HTTP methods.
        """
        fn_node = None
        for child in node.children:
            if child.type == "selector_expression":
                fn_node = child
                break
        if fn_node is None:
            return

        parts = _get_selector_parts(fn_node)
        if parts is None:
            return
        receiver, method = parts

        if receiver != "http":
            return
        if method not in ("HandleFunc", "Handle"):
            return

        args = _get_call_args(node)
        if not args:
            return

        first_arg = args[0]
        if first_arg.type != "interpreted_string_literal":
            return
        route = _string_literal_value(first_arg)

        endpoints.append(Endpoint(
            service_id=0,
            method=HttpMethod.ANY,
            route=route,
            source_file=file_path,
            line_number=node.start_point[0] + 1,
        ))

    def _extract_grpc_methods(
        self,
        root,
        registrations: dict[str, str],
        file_path: str,
        endpoints: list[Endpoint],
    ) -> None:
        """
        Find method_declaration nodes whose receiver type matches a registered
        gRPC server struct, and emit an endpoint for each.

        For each method_declaration like:
            func (s *productCatalogServer) ListProducts(ctx, req) (resp, error)
        where productCatalogServer is in registrations, creates an endpoint with
        method=ANY, route=ServiceName/MethodName, and gRPC metadata.
        """
        for node in root.children:
            if node.type != "method_declaration":
                continue

            receiver_type = self._get_method_receiver_type(node)
            if receiver_type is None:
                continue
            if receiver_type not in registrations:
                continue

            service_name = registrations[receiver_type]

            method_name_node = None
            for child in node.children:
                if child.type == "field_identifier":
                    method_name_node = child
                    break
            if method_name_node is None:
                continue
            method_name = _text(method_name_node)

            endpoints.append(Endpoint(
                service_id=0,
                method=HttpMethod.ANY,
                route=f"/{service_name}/{method_name}",
                source_file=file_path,
                line_number=node.start_point[0] + 1,
                proto_service=service_name,
                proto_method=method_name,
            ))

    def _get_method_receiver_type(self, node) -> str | None:
        """
        Extract the receiver type name from a method_declaration node.

        Handles both pointer receivers (s *Foo) and value receivers (s Foo).
        Returns the type_identifier text or None.
        """
        param_lists = [c for c in node.children if c.type == "parameter_list"]
        if not param_lists:
            return None
        receiver_list = param_lists[0]

        for param in receiver_list.children:
            if param.type == "parameter_declaration":
                for child in param.children:
                    if child.type == "pointer_type":
                        for inner in child.children:
                            if inner.type == "type_identifier":
                                return _text(inner)
                    if child.type == "type_identifier":
                        return _text(child)
        return None


class GoClientExtractor:
    """
    Extracts outbound HTTP and gRPC calls from Go source code.

    Supports http.Get, http.Post, http.NewRequest, grpc.Dial, and
    gRPC client stub call patterns.
    """

    language = Language.GO

    def extract_calls(self, source_code: bytes, file_path: str) -> list[Call]:
        tree = _pool.parse(source_code, Language.GO)
        root = tree.root_node
        calls: list[Call] = []

        grpc_dial_targets: dict[str, str] = {}
        client_services: dict[str, str] = {}

        for node in _walk(root):
            if node.type == "call_expression":
                self._check_http_get(node, file_path, calls)
                self._check_http_post(node, file_path, calls)
                self._check_http_new_request(node, file_path, calls)
                self._collect_grpc_dial(node, grpc_dial_targets)
                self._collect_grpc_new_client(node, client_services)
                self._check_chained_grpc_call(node, file_path, calls)

        self._extract_grpc_client_calls(root, client_services, grpc_dial_targets, file_path, calls)

        return calls

    def _check_http_get(self, node, file_path: str, calls: list[Call]) -> None:
        """
        Detect http.Get("url") calls and extract the target URL.
        """
        if not _is_selector_call(node, "http", "Get"):
            return

        args = _get_call_args(node)
        if not args:
            return

        first_arg = args[0]
        if first_arg.type != "interpreted_string_literal":
            return
        url = _string_literal_value(first_arg)

        calls.append(Call(
            service_id=0,
            target=url,
            source_file=file_path,
            line_number=node.start_point[0] + 1,
            call_type=CallType.HTTP,
            http_method=HttpMethod.GET,
        ))

    def _check_http_post(self, node, file_path: str, calls: list[Call]) -> None:
        """
        Detect http.Post("url", contentType, body) calls and extract the target URL.
        """
        if not _is_selector_call(node, "http", "Post"):
            return

        args = _get_call_args(node)
        if not args:
            return

        first_arg = args[0]
        if first_arg.type != "interpreted_string_literal":
            return
        url = _string_literal_value(first_arg)

        calls.append(Call(
            service_id=0,
            target=url,
            source_file=file_path,
            line_number=node.start_point[0] + 1,
            call_type=CallType.HTTP,
            http_method=HttpMethod.POST,
        ))

    def _check_http_new_request(self, node, file_path: str, calls: list[Call]) -> None:
        """
        Detect http.NewRequest("METHOD", "url", body) calls.

        Extracts both the HTTP method from the first argument and the
        target URL from the second argument.
        """
        if not _is_selector_call(node, "http", "NewRequest"):
            return

        args = _get_call_args(node)
        if len(args) < 2:
            return

        method_arg = args[0]
        url_arg = args[1]

        if method_arg.type != "interpreted_string_literal":
            return
        if url_arg.type != "interpreted_string_literal":
            return

        method_str = _string_literal_value(method_arg)
        url = _string_literal_value(url_arg)

        http_method = _HTTP_METHOD_MAP.get(method_str)

        calls.append(Call(
            service_id=0,
            target=url,
            source_file=file_path,
            line_number=node.start_point[0] + 1,
            call_type=CallType.HTTP,
            http_method=http_method,
        ))

    def _collect_grpc_dial(self, node, grpc_dial_targets: dict[str, str]) -> None:
        """
        Collect grpc.Dial("address") calls, mapping the assigned variable name
        to the dial target address.

        Looks for short_var_declaration parents to find the variable name that
        the connection is assigned to.
        """
        if not _is_selector_call(node, "grpc", "Dial"):
            return

        args = _get_call_args(node)
        if not args:
            return
        if args[0].type != "interpreted_string_literal":
            return

        target = _string_literal_value(args[0])

        parent = node.parent
        if parent is not None and parent.type == "expression_list":
            parent = parent.parent
        if parent is None or parent.type != "short_var_declaration":
            return

        for child in parent.children:
            if child.type == "expression_list":
                for ident in child.children:
                    if ident.type == "identifier" and _text(ident) != "_":
                        grpc_dial_targets[_text(ident)] = target
                        return

    def _collect_grpc_new_client(self, node, client_services: dict[str, str]) -> None:
        """
        Collect pb.New*Client(conn) calls, mapping the assigned variable name
        to the gRPC service name.

        The service name is extracted from the function name pattern New<Service>Client.
        """
        service_name = _extract_new_client_info(node)
        if service_name is None:
            return

        parent = node.parent
        if parent is not None and parent.type == "expression_list":
            parent = parent.parent
        if parent is None or parent.type != "short_var_declaration":
            return

        for child in parent.children:
            if child.type == "expression_list":
                for ident in child.children:
                    if ident.type == "identifier" and _text(ident) != "_":
                        client_services[_text(ident)] = service_name
                        return

    def _extract_grpc_client_calls(
        self,
        root,
        client_services: dict[str, str],
        grpc_dial_targets: dict[str, str],
        file_path: str,
        calls: list[Call],
    ) -> None:
        """
        Find calls on known gRPC client variables (e.g., client.ListProducts(ctx, req)).

        For each call_expression with a selector_expression whose receiver is a known
        client variable, emits a GRPC Call with target "ServiceName.MethodName".
        """
        if not client_services:
            return

        for node in _walk(root):
            if node.type != "call_expression":
                continue

            fn_node = None
            for child in node.children:
                if child.type == "selector_expression":
                    fn_node = child
                    break
            if fn_node is None:
                continue

            parts = _get_selector_parts(fn_node)
            if parts is None:
                continue
            receiver, method_name = parts

            if receiver not in client_services:
                continue

            service_name = client_services[receiver]

            calls.append(Call(
                service_id=0,
                target=f"{service_name}.{method_name}",
                source_file=file_path,
                line_number=node.start_point[0] + 1,
                call_type=CallType.GRPC,
                proto_service=service_name,
                proto_method=method_name,
            ))

    def _check_chained_grpc_call(self, node, file_path: str, calls: list[Call]) -> None:
        """
        Detect chained gRPC calls where the client constructor is not assigned to a variable.

        Matches patterns like:
            pb.NewProductCatalogServiceClient(conn).ListProducts(ctx, req)

        The AST structure is a call_expression whose function is a selector_expression.
        That selector_expression's operand is a call_expression matching New*Client,
        and its field_identifier is the RPC method name.
        """
        fn_node = node.child_by_field_name("function")
        if fn_node is None:
            for child in node.children:
                if child.type == "selector_expression":
                    fn_node = child
                    break
        if fn_node is None or fn_node.type != "selector_expression":
            return

        operand = fn_node.child_by_field_name("operand")
        method_field = fn_node.child_by_field_name("field")

        if operand is None or method_field is None:
            children = fn_node.children
            operand = None
            method_field = None
            for child in children:
                if child.type == "call_expression":
                    operand = child
                if child.type == "field_identifier":
                    method_field = child

        if operand is None or operand.type != "call_expression":
            return
        if method_field is None or method_field.type != "field_identifier":
            return

        service_name = _extract_new_client_info(operand)
        if service_name is None:
            return

        method_name = _text(method_field)

        calls.append(Call(
            service_id=0,
            target=f"{service_name}.{method_name}",
            source_file=file_path,
            line_number=node.start_point[0] + 1,
            call_type=CallType.GRPC,
            proto_service=service_name,
            proto_method=method_name,
        ))
