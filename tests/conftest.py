import pathlib

import pytest


@pytest.fixture
def toy_microservices_path() -> pathlib.Path:
    return pathlib.Path(__file__).parent / "fixtures" / "toy_microservices"
