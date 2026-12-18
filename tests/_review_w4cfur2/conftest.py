"""Snapshot-runner gating: the exploratory module and the checks whose workers import the export need run.py."""
import os
from pathlib import Path

import pytest

# process_worker.py and crash_worker.py load the reviewed revision from the export run.py names.
RUNNER_ONLY = {
    ("test_probes.py", "test_two_project_retries_race_pending_replacement"): ("W4CFUR2_EXPORT",),
    ("test_probes.py", "test_interpreter_exit_after_event_cross_project_retry"): ("W4CFUR2_EXPORT",),
}


def pytest_collection_modifyitems(config, items):
    for item in items:
        if item.path.parent != Path(__file__).parent:
            continue
        needs = RUNNER_ONLY.get((item.path.name, getattr(item, "originalname", item.name)), ())
        missing = [name for name in needs if not os.environ.get(name)]
        if missing:
            item.add_marker(pytest.mark.skip(reason="named review snapshot unavailable: " + ", ".join(missing)))


# test_exploratory.py holds stronger-policy probes that run only through `run.py REV --exploratory`.
class ExploratoryModule(pytest.Module):
    def _getobj(self):
        pytest.skip("runner-only module; use run.py REV --exploratory (W4CFUR2_EXPORT)", allow_module_level=True)


def pytest_pycollect_makemodule(module_path, parent):
    if (module_path.parent != Path(__file__).parent or module_path.name != "test_exploratory.py"
            or os.environ.get("W4CFUR2_EXPORT")):
        return None
    return ExploratoryModule.from_parent(parent, path=module_path)
