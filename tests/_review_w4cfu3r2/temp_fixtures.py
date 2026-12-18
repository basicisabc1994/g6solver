"""Ordinary workspace mkdir; inherit ACLs without changing permissions."""
import os
from pathlib import Path
import uuid

import pytest


class TempFactory:
    def mktemp(self, basename, numbered=True):
        path = Path(os.environ["W4CFU3R2_TEMP"]) / (basename + "-" + uuid.uuid4().hex[:8])
        path.mkdir(parents=True)
        return path


@pytest.fixture(scope="session")
def tmp_path_factory():
    return TempFactory()


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")
