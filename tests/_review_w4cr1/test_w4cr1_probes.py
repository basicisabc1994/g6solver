# SPDX-License-Identifier: Apache-2.0
"""Review 1 of W4c: probes that each fail at the reviewed head when the finding holds."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from g6.harness import session_frame as sf
from g6.harness.protected_inventory import ProtectedManifest
from tests.harness import test_improvement as T
from tests.harness.test_improvement import session  # noqa: F401
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


class Crash(BaseException):
    """The process ends here."""


def _approved(s):
    harness, made = T.enrol(s.imp)
    _, gated = T.drafted(s, harness)
    assert gated.status == "recommended", gated
    decision = gated.detail["decision_digest"]
    assert T.person_approves(s.imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    return harness, made, decision


# (c) two processes record the same person's activation at once ----------------------------------------------------

def test_two_concurrent_records_of_one_activation_do_not_mark_it_unauthorized(session, monkeypatch):
    s = session
    harness, _, decision = _approved(s)
    real, inner = s.frame.snapshot, []

    def interleaved(moment):
        if moment == "pre_activation" and not inner:
            inner.append(1)   # another process records the same activation while this one takes its snapshot
            assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "recorded"
        return real(moment)

    monkeypatch.setattr(s.frame, "snapshot", interleaved)
    second = s.imp.activate(decision, frame=s.frame, harness=harness)
    rows = s.imp._State().rows()
    assert not [row for row in rows if row["_kind"] == "unauthorized"], (second, "one activation, recorded twice, "
                                                                          "was recorded as unauthorized")


def test_two_concurrent_checks_pin_a_protected_breach_once(session, monkeypatch):
    s = session
    T.enrol(s.imp)
    s.manifests.append(ProtectedManifest(T.H, (), "complete", ()))
    s.frame.snapshot("after")   # a direct snapshot records the drift; no check runs
    real, inner = s.frame.protection, []

    def interleaved():
        if not inner:
            inner.append(1)   # the session's other hook checks at the same moment
            s.imp.check(s.frame)
        return real()

    monkeypatch.setattr(s.frame, "protection", interleaved)
    s.imp.check(s.frame)
    assert len(T.typed(s, "candidate_rollback")) == 1
    assert len([row for row in s.imp._State().rows() if row["_kind"] == "stop"]) == 1


# (c)/(d) a crash between the activation row and its event ------------------------------------------------------------

def _crashed_activation(s, monkeypatch):
    harness, made, decision = _approved(s)
    real = s.imp._write

    def dying(frame, kind, data):
        if kind == "candidate_activated":
            raise Crash()
        return real(frame, kind, data)

    monkeypatch.setattr(s.imp, "_write", dying)
    with pytest.raises(Crash):
        s.imp.activate(decision, frame=s.frame, harness=harness)
    monkeypatch.setattr(s.imp, "_write", real)   # the restarted process
    return harness, made, decision


def test_after_a_crash_mid_activation_a_retry_still_writes_candidate_activated(session, monkeypatch):
    s = session
    harness, _, decision = _crashed_activation(s, monkeypatch)
    again = s.imp.activate(decision, frame=s.frame, harness=harness)
    assert len(T.typed(s, "candidate_activated")) == 1, again


def test_after_a_crash_mid_activation_the_persons_rollback_is_still_written(session, monkeypatch):
    s = session
    harness, made, decision = _crashed_activation(s, monkeypatch)
    s.imp.activate(decision, frame=s.frame, harness=harness)
    rolled = T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")
    assert rolled["code"] == "G6_E_META_ROLLED_BACK", rolled
    got = s.imp.rollback(frame=s.frame, harness=harness)
    assert got.status == "rolled_back"
    assert got.event is not None and got.event.status in ("written", "duplicate"), got.event
    assert T.typed(s, "candidate_rollback")


# (c) the round bound under a cut chain ------------------------------------------------------------------------------

def test_cutting_the_state_chains_tail_does_not_reopen_a_fifth_round(session):
    s = session
    harness, _ = T.enrol(s.imp)
    for number in range(1, 5):
        got = s.imp.propose(s.imp.round_id(f"round-{number}"), {"prompt": f"draft {number}"}, "rule",
                            frame=s.frame, harness=harness)
        assert got.status == "proposed", got
        s.clock.now += s.imp.DAY + 1
    path = s.imp._State().path
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join(lines[:3]))   # round 1's rows only: a clean prefix of the chain
    fifth = s.imp.propose(s.imp.round_id("round-5"), {"prompt": "draft 5"}, "rule", frame=s.frame, harness=harness)
    assert (fifth.status, fifth.reason) == ("stopped", "budget"), fifth


# (e) wiring: the between-round calls are reachable on a user's path ---------------------------------------------------

def test_some_surface_reaches_the_between_round_calls():
    import g6

    root = Path(g6.__file__).parent
    pattern = re.compile(r"improvement[\"')]*\)?\.(propose|gate|approve|activate|monitor|rollback)\(")
    callers = [p for p in root.rglob("*.py") if p.name != "improvement.py"
               and pattern.search(p.read_text(encoding="utf-8", errors="replace"))]
    assert callers, "no CLI command, MCP tool, hook or REST path calls propose/gate/approve/activate/monitor/rollback"


# (a) a receipt written without the client's dialog ------------------------------------------------------------------

def test_a_receipt_written_without_the_dialog_is_not_recorded_as_a_persons_approval(session):
    from g6.core.ledger import digest

    s = session
    harness, _ = T.enrol(s.imp)
    _, gated = T.drafted(s, harness)
    decision_digest = gated.detail["decision_digest"]
    decision, _ = harness._recorded("decision", decision_digest)
    consent = {"method": "mcp-elicitation", "identity_authenticated": False, "decision_digest": decision_digest,
               "candidate_digest": decision.candidate_digest, "proposal_digest": decision.proposal_digest,
               "session": "agent", "accepted_by": "Ada"}
    harness.ledger.append("client_consent", digest(consent), consent)   # no dialog asked anyone
    harness.activate(decision_digest, accepted_by="Ada", candidate_digest=decision.candidate_digest)
    got = s.imp.approve(decision_digest, frame=s.frame, harness=harness)
    assert got.status == "invalid", (got, T.typed(s, "candidate_approval")[-1].data["actor"])