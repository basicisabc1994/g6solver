"""Use inherited directory ACLs, avoiding Python/pytest's mode-700 Win32 temp ACL.

No permission changes and no production lock/storage patches. Every test gets a
new ordinary directory beneath this review folder.
"""
import os
from pathlib import Path
import uuid

import pytest


class TempFactory:
    def mktemp(self, basename, numbered=True):
        path = Path(os.environ["W4CFUR1_TEMP"]) / (basename + "-" + uuid.uuid4().hex[:8])
        path.mkdir()
        return path


@pytest.fixture(scope="session")
def tmp_path_factory():
    return TempFactory()


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")


