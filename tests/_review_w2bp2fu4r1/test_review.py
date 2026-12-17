"""fu4 review 1: reviewer-written failing tests (run via run_review.py --rev REV)."""
from dataclasses import replace

import pytest

from g6.harness import control, session_frame
from g6.harness.workflow import record
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401

UNREADABLE = "G6_E_WORKFLOW_RECORD_UNREADABLE"
MISSING = object()


@pytest.fixture(autouse=True)
def isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def readings(disk):
    boundary = disk.frame.boundary
    return session_frame.effective_review_meters(
        record.ProjectRecord(disk.held.project), boundary.task, boundary.run)


def in_entry(disk, door):
    if door == "python":
        with control.reviewing("stop", disk.host.root, "HEAD", "Review routing"):
            return disk.host.evaluate(disk.host.root)
    return review_reply.review(disk.host.root, base="HEAD", task="Review routing", requirements=[])


# (b) N2: a legacy/ill-typed review meter row must read unreadable, never effective.
@pytest.mark.parametrize("field,value", [
    ("requests", MISSING), ("max_seconds", MISSING), ("complete", "yes"),
    ("requests", True), ("max_seconds", -1.0), ("max_requests", "3")],
    ids=["missing-requests", "missing-max_seconds", "str-complete",
         "bool-requests", "negative-max_seconds", "str-max_requests"])
def test_n2_ill_formed_review_meter_row_is_unreadable(disk, field, value):
    disk.host.mount("fast")
    disk.invoke("mcp")
    original = next(event for event in disk.events()
                    if event.kind == "budget_snapshot" and event.data.get("scope") == "review")
    payload = {key: v for key, v in original.data.items() if key != "w_version"}
    if value is MISSING:
        payload.pop(field)
    else:
        payload[field] = value
    assert disk.held.append(replace(original, event_id="f" * 64, data=payload, missing=()))
    effective, status = readings(disk)
    ids = [event.event_id for event in effective]
    assert (effective, status) == ((), UNREADABLE), (
        "forged row read as effective" if "f" * 64 in ids else "forged row silently dropped", field)


# (a) N1: an earlier own decision of this invocation that never linked (its fast opening was
# refused) must stay past work for the next direct review in the same invocation.
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_n1_unlinked_earlier_own_decision_does_not_void_next_review(disk, monkeypatch, door):
    disk.host.mount("fast")
    monkeypatch.setattr(session_frame.Frame, "open_review", lambda self, trigger, checkpoint, **kw:
                        session_frame.Review(self.boundary, trigger, checkpoint, **kw))
    real_annotate = disk.held.annotate
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        monkeypatch.setattr(disk.held, "annotate", lambda event: False)
        first = in_entry(disk, door)
        monkeypatch.setattr(disk.held, "annotate", real_annotate)
        second = in_entry(disk, door)
    assert route(first)["mode"] == "slow"
    assert [e.kind for e in disk.events()].count("review_invoked") == 1, "second review never linked"
    assert route(second)["mode"] == "fast"
