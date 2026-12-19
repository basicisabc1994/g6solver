"""Review wlearn-fu3 2: runtime state stays in this review's run folder; ordinary mkdir avoids tempfile ACLs."""
from pathlib import Path
import os
import uuid

import pytest


class ReviewTemp:
    def mktemp(self, basename, numbered=True):
        path = Path(os.environ["TEMP"]) / ("t" + uuid.uuid4().hex[:6])
        path.mkdir(parents=True)
        return path


@pytest.fixture(scope="session")
def tmp_path_factory():
    return ReviewTemp()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.originalname or request.node.name)
