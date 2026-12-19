# SPDX-License-Identifier: Apache-2.0
"""Gate named-archive review checks when their runner supplied no snapshot."""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent


def pytest_collection_modifyitems(items):
    """Named-archive checks need their review runner; never invent its source snapshot.

    Gate only the archive-identity and archive-worker nodes. Ordinary product
    probes in the same modules still collect and run against this checkout.
    """
    archives = {
        'tests/_review_w4cfu2r2/test_probes.py::test_no_certificate_bound_file_changed_since_review_1':
            ('W4CFU2R2_REPO', 'W4CFU2R2_REVISION'),
        'tests/_review_w4cfur1/test_probes.py::test_named_revision': ('W4CFUR1_EXPORT',),
        'tests/_review_w4cr2/test_probes.py::test_production_is_named_revision': ('W4CR2_EXPORT',),
        'tests/_review_w4cr3/test_probes.py::test_named_revision': ('W4CR3_EXPORT',),
        'tests/_review_w4cfur2/test_probes.py::test_two_project_retries_race_pending_replacement':
            ('W4CFUR2_EXPORT',),
        'tests/_review_w4cfur2/test_probes.py::test_interpreter_exit_after_event_cross_project_retry':
            ('W4CFUR2_EXPORT',),
    }
    for item in items:
        name = getattr(item, 'originalname', None)
        if not name:
            continue
        node = item.path.relative_to(ROOT).as_posix() + '::' + name
        missing = [name for name in archives.get(node, ()) if not os.environ.get(name)]
        if missing:
            item.add_marker(pytest.mark.skip(reason='named review snapshot unavailable: ' + ', '.join(missing)))


