from crosslink.models import (
    CallType,
    Edge,
    Endpoint,
    Framework,
    HttpMethod,
    Language,
    Service,
)


class TestModels:
    def test_service_creation(self) -> None:
        svc = Service(
            name="gateway",
            language=Language.PYTHON,
            framework=Framework.FLASK,
            root_path="/tmp/gateway",
        )
        assert svc.name == "gateway"
        assert svc.language == Language.PYTHON
        assert svc.id is None

    def test_endpoint_creation(self) -> None:
        ep = Endpoint(
            service_id=1,
            method=HttpMethod.GET,
            route="/users",
            source_file="app.py",
            line_number=10,
        )
        assert ep.route == "/users"
        assert ep.proto_service is None

    def test_edge_creation(self) -> None:
        edge = Edge(
            source_service_id=1,
            target_service_id=2,
            call_id=1,
        )
        assert edge.endpoint_id is None
