"""Review 2, limit FU2-3: two lock-free exports (or an export and lock-free corrections) share one `.part` name.

With the receipt lock in place, exports are serialised by it. On the lock-free path (lifecycle.py:839) a second export
started while the first is between writing `inspection.json.part` and moving it (`_store._replace_bytes`) writes the
same `.part` name and moves it first, so the first export's `os.replace` raises FileNotFoundError; g6_workflow_export
then gives its "open elsewhere ... ask again" reply. Asking again works. Corrections' leading `_drop_export` (which
removes `.part` files) does the same to a live lock-free export. This is the pre-LC4-3 behaviour, back in this state.
"""
import hashlib
import os

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("fu2 lock free exports project")
TASK = sha("fu2 lock free exports task")


def setup():
    record = ProjectRecord(PROJECT)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    (record.root / (policy.RECEIPTS + policy.LOCK)).mkdir()
    return record


@pytest.mark.parametrize("other", ["export", "corrections"])
def test_fu2_3_a_lock_free_export_can_fail_on_an_overlapping_request_and_asking_again_works_as_the_limit_states(
        home, monkeypatch, other):
    # LEAD NOTE 2026-12-01 (ruling FU2-3, stated limit): with a lock path that is not a regular file, two exports, or
    # an export and corrections, at the same moment can make one of them fail; asking again works.
    record = setup()
    real = os.replace
    ran = []

    def replace(src, dst, *args, **kwargs):
        if str(dst).endswith(policy.INSPECTION) and str(src).endswith(policy.PART) and not ran:
            ran.append("started")                                      # the other request runs once
            ran.append(lifecycle.export(PROJECT) if other == "export" else lifecycle.apply_corrections(PROJECT))
        return real(src, dst, *args, **kwargs)
    monkeypatch.setattr(os, "replace", replace)
    with pytest.raises(OSError):
        lifecycle.export(PROJECT)
    lifecycle.export(PROJECT)                                          # asking again works
    assert (record.root / policy.INSPECTION).exists()
    from pathlib import Path
    text = " ".join((Path(__file__).resolve().parents[2] / "docs/product_global_specs/workflow_storage_policy.md")
                    .read_text(encoding="utf-8").split())
    assert ("In that state two exports, or an export and corrections, at the same moment can make one of them fail; "
            "asking again works.") in text


def test_fu2_3_control_two_lock_free_exports_one_after_the_other(home):
    record = setup()
    lifecycle.export(PROJECT)
    lifecycle.export(PROJECT)
    assert (record.root / policy.INSPECTION).exists()
