"""Keep review temporary state local without pytest's ACL-changing mkdir."""
from pathlib import Path
import uuid

import pytest


@pytest.fixture(scope="session")
def tmp_path_factory():
    class LocalFactory:
        root = Path(__file__).parent / "runtime" / uuid.uuid4().hex

        def getbasetemp(self):
            self.root.mkdir(parents=True, exist_ok=True)
            return self.root

        def mktemp(self, basename, numbered=True):
            path = self.getbasetemp() / (basename + "-" + uuid.uuid4().hex)
            path.mkdir()
            return path

    return LocalFactory()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.originalname or "test")
