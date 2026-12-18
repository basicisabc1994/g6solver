"""Review 3 of w4c-fu4: probes. Production is imported only from the runner's git archive of REV.

Real ProjectRecords, typed writer, session state and locator hints. Injections: a process cut modelled as a
BaseException raised instead of the one os.replace that publishes the session state (as repair 3's own tests do),
and a real Windows ACL on this test's OWN fixture folder (no patch of any read): a deny ACE on the hinted approval
chain and on its runs folder's listing, so os.lstat of the chain fails with EACCES (WinError 5) while the hint
itself stays readable. Every ACE this test adds is removed in a finally block.
"""
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import pytest

from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import load_session, session_path
from g6.harness.workflow.typed_writer import append_typed
from tests.workflow.kit import PROJECT, TASK, started

SESSION = "d" * 64
OCCURRENCE = "f" * 64
EVERYONE = "*S-1-1-0"

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows ACL fixture")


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


def decision(record, run, kind):
    data = dict(gate_event="b" * 64, candidate_sha256="c" * 64, actor="person", result=kind, generation=0)
    if kind == "approved":
        data["approval_sha256"] = "a" * 64
    return append_typed(record, TASK, run, "candidate_approval", session_id=SESSION, phase="unknown",
                        occurrence_id=OCCURRENCE, data=data)


def positions(record):
    return sorted((e.data["seq"], e.kind) for e in record.events() if e.data.get("session_id") == SESSION)


def icacls(*args):
    subprocess.run(["icacls", *map(str, args)], check=True, capture_output=True)


@contextmanager
def unstatable(chain: Path):
    """os.lstat(chain) -> PermissionError (EACCES); the chain's bytes and every other run file are untouched."""
    icacls(chain, "/deny", f"{EVERYONE}:(RA,REA,RD,X)")
    try:
        icacls(chain.parent, "/deny", f"{EVERYONE}:(RD)")
        try:
            yield
        finally:
            icacls(chain.parent, "/remove:d", EVERYONE)
    finally:
        icacls(chain, "/remove:d", EVERYONE)


@pytest.mark.parametrize("kind", ["declined", "approved", "missing", "invalid"])
def test_unstatable_hinted_approval_chain_is_unknown_never_an_empty_chain(record, monkeypatch, kind):
    """Claims 1 and 2 / focus (a)(b): an approval reaches the ledger as its run's first session event and the state
    publication is cut. Its locator hint is readable, so the next writer (in ANOTHER run) reads the hinted chain.
    That chain's lstat fails with EACCES: unknown (record_unreadable), nothing appended, or a fresh position (2).
    Never a second event at the approval's unpublished position 1."""
    first = started(record)
    assert hook(record, first).seq == 0
    own_run = started(record, "approval")
    path = session_path(record, SESSION)
    chain = record.run_chain(TASK, own_run).path
    real_replace = os.replace

    def replace(source, destination, *args, **kwargs):
        if Path(destination) == path and chain.exists() and b"candidate_approval" in chain.read_bytes():
            raise Cut("after append, before publish")
        return real_replace(source, destination, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", replace)
        with pytest.raises(Cut):
            decision(record, own_run, kind)
    assert [s for s, k in positions(record) if k == "candidate_approval"] == [1]
    assert load_session(record, SESSION, TASK)["next_seq"] == 1  # unpublished
    with unstatable(chain):
        with pytest.raises(PermissionError):
            os.lstat(chain)
        following = hook(record, first)
    seqs = [s for s, _ in positions(record)]
    later = hook(record, first)
    assert len(seqs) == len(set(seqs)), ("a position was reused while the hinted chain was unreadable", following,
                                         positions(record), later)
    assert (following.status == "written" and following.seq == 2
            or following.missing == ("record_unreadable",)), following
    assert later.status == "written", later


def test_unstatable_session_state_is_unknown_not_a_damaged_session(record):
    """Claim 2 / focus (b): the published state file's lstat fails with EACCES (deny ACE on the file and on its
    sessions folder's listing; its bytes are intact). The next writer must report unknown (record_unreadable), append
    nothing and publish nothing; the session continues once the file is readable again. Never session_invalid, as if
    the stored state were damaged."""
    run = started(record)
    assert hook(record, run).seq == 0
    assert hook(record, run).seq == 1
    path = session_path(record, SESSION)
    before = path.read_bytes()
    with unstatable(path):
        with pytest.raises(PermissionError):
            os.lstat(path)
        held = hook(record, run)
    after = hook(record, run)
    assert held.missing == ("record_unreadable",), (held, positions(record))
    assert [s for s, _ in positions(record)] == [0, 1, 2], positions(record)
    assert after.status == "written" and after.seq == 2, after
    assert before != path.read_bytes()  # published by the later write only
