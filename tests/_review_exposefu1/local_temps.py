"""Fixture-compatible temp paths without pytest's sandbox-incompatible private basetemp."""
from pathlib import Path
from uuid import uuid4
import pytest

class Temps:
    def mktemp(self, basename, **kwargs):
        path = Path(__file__).resolve().parent / "review_tmp" / (basename + "_" + uuid4().hex[:10])
        path.mkdir(parents=True)
        return path

@pytest.fixture(scope="session")
def tmp_path_factory():
    return Temps()

@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name.split("[")[0][:35])
