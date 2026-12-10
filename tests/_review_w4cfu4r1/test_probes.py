"""Review 1 of w4c-fu4: probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, typed writer, session state and lifecycle. Injections: a Windows reader handle on the state
file (a real sharing violation, no patch) or, to model a process cut, a BaseException raised instead of the one
os.replace that publishes the state (as the repair's own hint-window test does).
"""
import os
from pathlib import Path

import pytest

from g6.harness.workflow import policy
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import load_accounting, load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import PROJECT, TASK, started

SESSION = "d" * 64
APPROVED = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="approved",
                generation=0, approval_sha256="a" * 64)
# A declined decision carries no receipt (approval_sha256 is optional), so record.py writes no receipt locator.
DECLINED = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result="declined", generation=0)


class Cut(BaseException):
    """A process cut: no ordinary rollback runs."""


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return ProjectRecord(PROJECT)


def hook(record, run):
    return append_typed(record, TASK, run, "hook_observed", session_id=SESSION, phase="unknown",
                        data=dict(event="prompt", input_schema="valid"))


def state_file(record):
    """The single state file at fu4; the legacy index at earlier revisions (both carry next_seq)."""
    path = session_path(record, SESSION)
    return path


def session_positions(record):
    return sorted((e.data["seq"], e.kind, e.run) for e in record.events() if e.data.get("session_id") == SESSION)


@pytest.mark.parametrize("fault", ["cut", "held"])
@pytest.mark.parametrize("decision", ["declined", "approved"])
def test_approval_first_in_its_run_keeps_its_position_after_an_unpublished_state(record, monkeypatch, decision,
                                                                                  fault):
    """Claim 3 / focus (a)(c): a candidate_approval reaches the ledger, then its one state publication is cut (or a
    Windows reader holds the state file). The approval is the session's first event in its run, so the published
    accounting does not name that run. The next writer in ANOTHER run of the session must not reuse the approval's
    position, and the approval's own run must stay writable (no duplicate position, no session_invalid)."""
    if fault == "held" and os.name != "nt":
        pytest.skip("a reader handle blocks replacement only on Windows")
    first = started(record)
    assert hook(record, first).status == "written"  # position 0, published, runs = [first]
    approval_run = started(record, "approval-run")
    data = APPROVED if decision == "approved" else DECLINED
    path = state_file(record)
    real_replace = os.replace

    chain = record.run_chain(TASK, approval_run).path

    def replace(source, destination, *args, **kwargs):
        # Cut only a session publication that comes AFTER the approval reached the ledger (the hint window). A
        # revision that reserves before appending publishes first and is not cut there.
        if Path(destination) == path and chain.exists() and b"candidate_approval" in chain.read_bytes():
            raise Cut("process cut at the state publication")
        return real_replace(source, destination, *args, **kwargs)

    if fault == "cut":
        with monkeypatch.context() as patch:
            patch.setattr(os, "replace", replace)
            try:
                result = append_typed(record, TASK, approval_run, "candidate_approval", session_id=SESSION,
                                      phase="unknown", occurrence_id="f" * 64, data=data)
            except Cut:
                result = None
    else:
        with path.open("rb"):
            result = append_typed(record, TASK, approval_run, "candidate_approval", session_id=SESSION,
                                  phase="unknown", occurrence_id="f" * 64, data=data)
    stored = [e for e in record.events() if e.kind == "candidate_approval"]
    if not stored:
        pytest.skip(f"this revision refused the approval before its append ({result}); no hint window to recover")
    assert len(stored) == 1 and stored[0].data["seq"] == 1, stored
    following = hook(record, first)  # another run of the same session
    assert following.status == "written", following
    assert following.seq == 2, ("the next writer reused the stored approval's position", following,
                                session_positions(record))
    again = hook(record, approval_run)  # the approval's own run
    assert again.status == "written" and again.seq == 3, (again, session_positions(record))
    seqs = [s for s, _, _ in session_positions(record)]
    assert seqs == sorted(set(seqs)), session_positions(record)
    assert load_session(record, SESSION, TASK)["next_seq"] == 4
    assert load_accounting(record, SESSION)["event_count"] >= 4
