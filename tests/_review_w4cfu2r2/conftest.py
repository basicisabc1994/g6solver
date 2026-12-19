"""Snapshot-runner gating: only the checks that read the reviewed repository need run.py."""
import os
from pathlib import Path

import pytest

# The archive-identity check compares the reviewed revision in its own repository; run.py names both.
RUNNER_ONLY = {
    ("test_probes.py", "test_no_certificate_bound_file_changed_since_review_1"): ("W4CFU2R2_REPO", "W4CFU2R2_REVISION"),
}


def pytest_collection_modifyitems(config, items):
    for item in items:
        if item.path.parent != Path(__file__).parent:
            continue
        needs = RUNNER_ONLY.get((item.path.name, getattr(item, "originalname", item.name)), ())
        missing = [name for name in needs if not os.environ.get(name)]
        if missing:
            item.add_marker(pytest.mark.skip(reason="named review snapshot unavailable: " + ", ".join(missing)))
