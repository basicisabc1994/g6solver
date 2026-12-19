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
        path = Path(os.environ["W4CR3_TEMP"]) / (basename + "-" + uuid.uuid4().hex[:8])
        path.mkdir()
        return path


@pytest.fixture(scope="session")
def tmp_path_factory():
    return TempFactory()


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")


# Snapshot-runner collection only: run.py exports the reviewed revision and names
# its temp folder; without them no check here has a revision or a temp folder.
class SnapshotModule(pytest.Module):
    def _getobj(self):
        pytest.skip("runner-only module; use its W4CR3_EXPORT runner (run.py)", allow_module_level=True)


def pytest_pycollect_makemodule(module_path, parent):
    if module_path.parent != Path(__file__).parent or (
            os.environ.get("W4CR3_EXPORT") and os.environ.get("W4CR3_TEMP")):
        return None
    return SnapshotModule.from_parent(parent, path=module_path)
