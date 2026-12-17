"""LEAD NOTE round 2 R7: boundaries needs the snapshot runner's sensitive-op fixture."""
import os
from pathlib import Path

import pytest


class SnapshotModule(pytest.Module):
    def _getobj(self):
        pytest.skip("runner-only module; use its REVIEW_SNAPSHOT runner", allow_module_level=True)


def pytest_pycollect_makemodule(module_path, parent):
    if (module_path.parent == Path(__file__).parent and module_path.name == "test_boundaries.py"
            and not os.environ.get("REVIEW_SNAPSHOT")):
        return SnapshotModule.from_parent(parent, path=module_path)
    return None
