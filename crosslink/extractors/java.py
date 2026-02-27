"""Java extractor for Spring Boot endpoint/call patterns."""

from __future__ import annotations

from crosslink.models import Call, CallType, Endpoint, HttpMethod, Language
from crosslink.parsing import ParserPool

_pool = ParserPool()

_MAPPING_ANNOTATION_TO_METHOD: dict[str, HttpMethod] = {
    "GetMapping": HttpMethod.GET,
    "PostMapping": HttpMethod.POST,
    "PutMapping": HttpMethod.PUT,
    "DeleteMapping": HttpMethod.DELETE,
    "PatchMapping": HttpMethod.PATCH,
}

_REST_TEMPLATE_METHOD_TO_HTTP: dict[str, HttpMethod] = {
    "getForObject": HttpMethod.GET,
    "getForEntity": HttpMethod.GET,
    "postForObject": HttpMethod.POST,
    "postForEntity": HttpMethod.POST,
    "postForLocation": HttpMethod.POST,
    "put": HttpMethod.PUT,
    "patchForObject": HttpMethod.PATCH,
    "delete": HttpMethod.DELETE,
    "exchange": HttpMethod.ANY,
}

_REQUEST_METHOD_MAP: dict[str, HttpMethod] = {
    "GET": HttpMethod.GET,
    "POST": HttpMethod.POST,
    "PUT": HttpMethod.PUT,
    "DELETE": HttpMethod.DELETE,
    "PATCH": HttpMethod.PATCH,
    "HEAD": HttpMethod.HEAD,
    "OPTIONS": HttpMethod.OPTIONS,
}

_GRPC_STUB_FACTORIES = {"newBlockingStub", "newFutureStub", "newStub"}


def _get_annotation_name(node) -> str | None:
    """
    Return the annotation name from a marker_annotation or annotation node.

    marker_annotation: @Foo         -> children: [@, identifier]
    annotation:        @Foo("bar")  -> children: [@, identifier, annotation_argument_list]
    """
    for child in node.children:
        if child.type == "identifier":
            return child.text.decode()
    return None


def _get_string_from_annotation_args(arg_list_node) -> str | None:
    """
    Extract the string literal value from an annotation_argument_list.

    Handles both bare string arguments like @GetMapping("/path") and
    named value= arguments like @RequestMapping(value="/path").
    """
    for child in arg_list_node.children:
        if child.type == "string_literal":
            return _extract_string_literal(child)
        if child.type == "element_value_pair":
            key_name = None
            for pair_child in child.children:
                if pair_child.type == "identifier":
                    key_name = pair_child.text.decode()
                if pair_child.type == "string_literal" and key_name == "value":
                    return _extract_string_literal(pair_child)
    return None


def _get_request_method_from_annotation_args(arg_list_node) -> HttpMethod:
    """
    Extract the HTTP method from a @RequestMapping annotation's method= parameter.

    Returns HttpMethod.ANY if no method= is specified.
    """
    for child in arg_list_node.children:
        if child.type == "element_value_pair":
            key_name = None
            for pair_child in child.children:
                if pair_child.type == "identifier":
                    key_name = pair_child.text.decode()
                if pair_child.type == "field_access" and key_name == "method":
                    method_name = pair_child.children[-1].text.decode()
                    return _REQUEST_METHOD_MAP.get(method_name, HttpMethod.ANY)
    return HttpMethod.ANY


def _extract_string_literal(node) -> str:
    """
    Extract the text content from a tree-sitter string_literal node.

    The string_literal node contains quote delimiters and a string_fragment child.
    """
    for child in node.children:
        if child.type == "string_fragment":
            return child.text.decode()
    return ""


def _normalize_route(prefix: str, path: str) -> str:
    """
    Combine a class-level route prefix with a method-level path.

    Ensures exactly one slash between segments and a leading slash.
    """
    combined = prefix.rstrip("/") + "/" + path.lstrip("/")
    if not combined.startswith("/"):
        combined = "/" + combined
    return combined


def _has_annotation(modifiers_node, name: str) -> bool:
    """
    Check whether a modifiers node contains an annotation (marker or regular) with the given name.
    """
    for child in modifiers_node.children:
        if child.type in ("marker_annotation", "annotation"):
            if _get_annotation_name(child) == name:
                return True
    return False


def _get_superclass_text(class_node) -> str | None:
    """
    Return the full text of the superclass from a class_declaration's superclass node.
    """
    for child in class_node.children:
        if child.type == "superclass":
            for sc_child in child.children:
                if sc_child.type in ("type_identifier", "scoped_type_identifier"):
                    return sc_child.text.decode()
    return None


def _find_class_declarations(root_node):
    """
    Yield all class_declaration nodes anywhere in the tree.
    """
    if root_node.type == "class_declaration":
        yield root_node
    for child in root_node.children:
        yield from _find_class_declarations(child)


def _find_method_declarations(class_body_node):
    """
    Yield all method_declaration nodes that are direct children of a class body.
    """
    for child in class_body_node.children:
        if child.type == "method_declaration":
            yield child


def _find_method_invocations(node):
    """
    Recursively yield all method_invocation nodes in the tree.
    """
    if node.type == "method_invocation":
        yield node
    for child in node.children:
        yield from _find_method_invocations(child)


def _find_local_variable_declarations(node):
    """
    Recursively yield all local_variable_declaration nodes in the tree.
    """
    if node.type == "local_variable_declaration":
        yield node
    for child in node.children:
        yield from _find_local_variable_declarations(child)


class JavaServerExtractor:
    """
    Extracts HTTP endpoints (Spring Boot) and gRPC service methods from Java source files.
    """

    language = Language.JAVA

    def extract_endpoints(self, source_code: bytes, file_path: str) -> list[Endpoint]:
        tree = _pool.parse(source_code, Language.JAVA)
        endpoints: list[Endpoint] = []

        for cls_node in _find_class_declarations(tree.root_node):
            endpoints.extend(self._extract_spring_endpoints(cls_node, file_path))
            endpoints.extend(self._extract_grpc_server_methods(cls_node, file_path))

        return endpoints

    def _extract_spring_endpoints(self, cls_node, file_path: str) -> list[Endpoint]:
        """
        Extract Spring Boot HTTP endpoints from a class declaration.

        Finds @RestController/@Controller classes, extracts class-level @RequestMapping prefix,
        then processes each method with mapping annotations.
        """
        modifiers = None
        class_body = None
        for child in cls_node.children:
            if child.type == "modifiers":
                modifiers = child
            elif child.type == "class_body":
                class_body = child

        if modifiers is None or class_body is None:
            return []

        is_controller = (
            _has_annotation(modifiers, "RestController")
            or _has_annotation(modifiers, "Controller")
        )
        if not is_controller:
            return []

        class_prefix = self._get_class_request_mapping_prefix(modifiers)

        endpoints: list[Endpoint] = []
        for method_node in _find_method_declarations(class_body):
            endpoint = self._extract_method_endpoint(method_node, class_prefix, file_path)
            if endpoint is not None:
                endpoints.append(endpoint)

        return endpoints

    def _get_class_request_mapping_prefix(self, modifiers_node) -> str:
        """
        Extract the path prefix from a class-level @RequestMapping annotation.

        Returns empty string if no @RequestMapping is present on the class.
        """
        for child in modifiers_node.children:
            if child.type == "annotation":
                ann_name = _get_annotation_name(child)
                if ann_name == "RequestMapping":
                    for ann_child in child.children:
                        if ann_child.type == "annotation_argument_list":
                            path = _get_string_from_annotation_args(ann_child)
                            if path is not None:
                                return path
        return ""

    def _extract_method_endpoint(self, method_node, class_prefix: str, file_path: str) -> Endpoint | None:
        """
        Extract an Endpoint from a single method declaration if it has a Spring mapping annotation.
        """
        modifiers = None
        for child in method_node.children:
            if child.type == "modifiers":
                modifiers = child
                break

        if modifiers is None:
            return None

        for child in modifiers.children:
            if child.type in ("marker_annotation", "annotation"):
                ann_name = _get_annotation_name(child)
                if ann_name is None:
                    continue

                if ann_name in _MAPPING_ANNOTATION_TO_METHOD:
                    http_method = _MAPPING_ANNOTATION_TO_METHOD[ann_name]
                    path = ""
                    if child.type == "annotation":
                        for ann_child in child.children:
                            if ann_child.type == "annotation_argument_list":
                                extracted = _get_string_from_annotation_args(ann_child)
                                if extracted is not None:
                                    path = extracted
                    route = _normalize_route(class_prefix, path)
                    return Endpoint(
                        service_id=0,
                        method=http_method,
                        route=route,
                        source_file=file_path,
                        line_number=method_node.start_point[0] + 1,
                    )

                if ann_name == "RequestMapping" and child.type == "annotation":
                    path = ""
                    http_method = HttpMethod.ANY
                    for ann_child in child.children:
                        if ann_child.type == "annotation_argument_list":
                            extracted = _get_string_from_annotation_args(ann_child)
                            if extracted is not None:
                                path = extracted
                            http_method = _get_request_method_from_annotation_args(ann_child)
                    route = _normalize_route(class_prefix, path)
                    return Endpoint(
                        service_id=0,
                        method=http_method,
                        route=route,
                        source_file=file_path,
                        line_number=method_node.start_point[0] + 1,
                    )

        return None

    def _extract_grpc_server_methods(self, cls_node, file_path: str) -> list[Endpoint]:
        """
        Extract gRPC service method endpoints from classes extending *ImplBase.

        Detects the service name from the superclass (e.g., AdServiceGrpc.AdServiceImplBase)
        and extracts all @Override methods as gRPC endpoints.
        """
        superclass_text = _get_superclass_text(cls_node)
        if superclass_text is None or not superclass_text.endswith("ImplBase"):
            return []

        parts = superclass_text.split(".")
        grpc_outer = parts[0] if len(parts) >= 2 else superclass_text
        service_name = grpc_outer.replace("Grpc", "")

        class_body = None
        for child in cls_node.children:
            if child.type == "class_body":
                class_body = child
                break

        if class_body is None:
            return []

        endpoints: list[Endpoint] = []
        for method_node in _find_method_declarations(class_body):
            method_name = None
            has_override = False
            for child in method_node.children:
                if child.type == "identifier":
                    method_name = child.text.decode()
                if child.type == "modifiers":
                    has_override = _has_annotation(child, "Override")

            if method_name is not None and has_override:
                endpoints.append(Endpoint(
                    service_id=0,
                    method=HttpMethod.POST,
                    route=f"/{service_name}/{method_name}",
                    source_file=file_path,
                    line_number=method_node.start_point[0] + 1,
                    proto_service=service_name,
                    proto_method=method_name,
                ))

        return endpoints


class JavaClientExtractor:
    """
    Extracts outbound HTTP calls (RestTemplate) and gRPC stub calls from Java source files.
    """

    language = Language.JAVA

    def extract_calls(self, source_code: bytes, file_path: str) -> list[Call]:
        tree = _pool.parse(source_code, Language.JAVA)
        calls: list[Call] = []

        calls.extend(self._extract_rest_template_calls(tree.root_node, file_path))
        calls.extend(self._extract_grpc_stub_calls(tree.root_node, file_path))

        return calls

    def _extract_rest_template_calls(self, root_node, file_path: str) -> list[Call]:
        """
        Extract HTTP calls made via RestTemplate methods.

        Detects patterns like restTemplate.getForObject("url", ...) and maps the
        method name to an HTTP method.
        """
        calls: list[Call] = []

        for invocation in _find_method_invocations(root_node):
            method_name = None
            receiver_name = None
            for child in invocation.children:
                if child.type == "identifier":
                    if receiver_name is None:
                        receiver_name = child.text.decode()
                    else:
                        method_name = child.text.decode()

            if method_name is None or method_name not in _REST_TEMPLATE_METHOD_TO_HTTP:
                continue

            arg_list = None
            for child in invocation.children:
                if child.type == "argument_list":
                    arg_list = child
                    break

            if arg_list is None:
                continue

            first_string = None
            for child in arg_list.children:
                if child.type == "string_literal":
                    first_string = _extract_string_literal(child)
                    break

            if first_string is None:
                continue

            http_method = _REST_TEMPLATE_METHOD_TO_HTTP[method_name]

            if method_name == "exchange":
                http_method = self._extract_exchange_http_method(arg_list)

            calls.append(Call(
                service_id=0,
                target=first_string,
                source_file=file_path,
                line_number=invocation.start_point[0] + 1,
                call_type=CallType.HTTP,
                http_method=http_method,
            ))

        return calls

    def _extract_exchange_http_method(self, arg_list_node) -> HttpMethod:
        """
        Extract the HTTP method from a RestTemplate.exchange() call's second argument.

        The second argument is typically HttpMethod.GET, HttpMethod.POST, etc.
        """
        args = [
            child for child in arg_list_node.children
            if child.type not in ("(", ")", ",")
        ]
        if len(args) >= 2:
            second_arg = args[1]
            if second_arg.type == "field_access":
                method_text = second_arg.children[-1].text.decode()
                return _REQUEST_METHOD_MAP.get(method_text, HttpMethod.ANY)
        return HttpMethod.ANY

    def _extract_grpc_stub_calls(self, root_node, file_path: str) -> list[Call]:
        """
        Extract gRPC client calls by finding stub creation via newBlockingStub/newFutureStub/newStub
        and then finding method invocations on those stub variables.
        """
        stub_vars: dict[str, str] = {}

        for decl in _find_local_variable_declarations(root_node):
            var_name = None
            service_name = None
            for child in decl.children:
                if child.type == "variable_declarator":
                    for vc in child.children:
                        if vc.type == "identifier":
                            var_name = vc.text.decode()
                        if vc.type == "method_invocation":
                            service_name = self._extract_grpc_service_from_stub_creation(vc)
            if var_name is not None and service_name is not None:
                stub_vars[var_name] = service_name

        calls: list[Call] = []

        for invocation in _find_method_invocations(root_node):
            receiver = None
            method_name = None
            for child in invocation.children:
                if child.type == "identifier":
                    if receiver is None:
                        receiver = child.text.decode()
                    else:
                        method_name = child.text.decode()

            if receiver in stub_vars and method_name is not None:
                service_name = stub_vars[receiver]
                calls.append(Call(
                    service_id=0,
                    target=f"{service_name}.{method_name}",
                    source_file=file_path,
                    line_number=invocation.start_point[0] + 1,
                    call_type=CallType.GRPC,
                    proto_service=service_name,
                    proto_method=method_name,
                ))

        return calls

    def _extract_grpc_service_from_stub_creation(self, invocation_node) -> str | None:
        """
        Extract the gRPC service name from a stub factory call like
        ProductCatalogServiceGrpc.newBlockingStub(channel).

        Returns the service name (e.g., 'ProductCatalogService') or None.
        """
        receiver = None
        method_name = None
        for child in invocation_node.children:
            if child.type == "identifier":
                if receiver is None:
                    receiver = child.text.decode()
                else:
                    method_name = child.text.decode()

        if method_name in _GRPC_STUB_FACTORIES and receiver is not None:
            return receiver.replace("Grpc", "")
        return None
