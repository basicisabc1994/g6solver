"""Ordinary mkdir fixtures inherit ACLs; no permissions or production storage changes."""
import os
from pathlib import Path
import uuid
import pytest


class TempFactory:
    def mktemp(self, basename, numbered=True):
        path = Path(os.environ["W4CFUR2_TEMP"]) / (basename + "-" + uuid.uuid4().hex[:8])
        path.mkdir()
        return path


@pytest.fixture(scope="session")
def tmp_path_factory():
    return TempFactory()


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")
