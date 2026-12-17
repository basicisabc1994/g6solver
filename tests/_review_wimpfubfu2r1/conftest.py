"""LEAD NOTE 2026-12-18 group B review folders: snapshot-runner collection only."""
import os
from pathlib import Path

import pytest


class SnapshotModule(pytest.Module):
    def _getobj(self):
        pytest.skip("runner-only module; use its REVIEW_SNAPSHOT runner", allow_module_level=True)


def pytest_pycollect_makemodule(module_path, parent):
    if module_path.parent != Path(__file__).parent or os.environ.get("REVIEW_SNAPSHOT"):
        return None
    if module_path.name not in ('test_inventory.py', 'test_preservation.py', 'test_state.py'):
        return None
    return SnapshotModule.from_parent(parent, path=module_path)
