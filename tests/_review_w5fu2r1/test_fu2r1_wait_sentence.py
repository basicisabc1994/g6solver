"""Review 1 of the lifecycle follow-up 2: policy 140-141, word for word, through the person's tools.

"Likewise an export or corrections started while a deletion, an expiry or another export holds that lock waits up
to the lock's timeout and then replies `incomplete`; asking again works."
`g6_workflow_export` and `g6_workflow_correct` each run `expire` first, and `expire` waits on the same lock.
"""
import hashlib
import json
import threading
import time

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord
from g6.mcp import workflow
from g6.workforce.receipt_store import _locked


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


TASK = sha("fu2r1 wait task")
TIMEOUT = 5                                                          # receipt_store._locked's deadline


def setup(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    project = workflow._project(str(repo))
    record = ProjectRecord(project)
    record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    target = record.events(task=TASK)[0].event_id
    (record.root / policy.CORRECTIONS).write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": target, "action": "annotate", "note": "a note", "by": "person"}]}), encoding="utf-8")
    return str(repo), record


def while_held(record, call):
    """``call`` on its own thread while this thread holds the receipt lock (as a long deletion or expiry does)."""
    out = []
    with _locked(record.root / policy.RECEIPTS):
        start = time.monotonic()
        thread = threading.Thread(target=lambda: out.append(call()))
        thread.start()
        thread.join(timeout=60)
        took = time.monotonic() - start
    assert not thread.is_alive()
    return out[0], took


@pytest.mark.parametrize("tool", ["export", "correct"])
def test_r1_5_the_tool_waits_up_to_the_locks_timeout_and_then_replies_incomplete(home, tmp_path, tool):
    repo, record = setup(tmp_path)
    reply, took = while_held(record, lambda: getattr(workflow, tool)(repo))
    assert reply["result"] == {"status": "incomplete"}, reply["result"]
    # LEAD NOTE 2026-12-02 (ruling R1-2): the policy now states that through the tool the wait is up to twice the
    # lock's timeout, because the tool's leading expiry waits first. Pin that bound and the sentence.
    assert took < TIMEOUT * 2 * 1.25, f"g6_workflow_{tool} waited {took:.1f} s"
    from pathlib import Path
    doc = " ".join((Path(__file__).resolve().parents[2] / "docs" / "product_global_specs"
                    / "workflow_storage_policy.md").read_text(encoding="utf-8").split())
    assert "twice" in doc


@pytest.mark.parametrize("tool", ["export", "correct"])
def test_r1_5_control_asking_again_once_the_lock_is_free_works(home, tmp_path, tool):
    repo, _record = setup(tmp_path)
    assert getattr(workflow, tool)(repo)["result"]["status"] in ("written", "applied")
