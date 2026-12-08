# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""W4c repair regressions: real stores and typed writes, fake review execution only."""
from __future__ import annotations

from dataclasses import replace

import pytest

from g6.harness import session_frame as sf
from g6.harness.protected_inventory import ProtectedManifest
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness import test_improvement as T
from tests.harness.test_improvement import session  # noqa: F401
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401


class Crash(BaseException):
    """A process ending between durable writes."""


def approved(s, *, record=True):
    harness, made = T.enrol(s.imp)
    _, gated = T.drafted(s, harness)
    decision = gated.detail["decision_digest"]
    assert T.person_approves(s.imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    if record:
        assert s.imp.approve(decision, frame=s.frame, harness=harness).status == "approved"
    return harness, made, decision


def crash_activation(s, monkeypatch, *, after_write=False):
    harness, made, decision = approved(s)
    real = s.imp._write

    def dying(frame, kind, data):
        if kind == "candidate_activated":
            if after_write:
                real(frame, kind, data)
            raise Crash()
        return real(frame, kind, data)

    with monkeypatch.context() as patch:
        patch.setattr(s.imp, "_write", dying)
        with pytest.raises(Crash):
            s.imp.activate(decision, frame=s.frame, harness=harness)
    return harness, made, decision


def test_concurrent_activation_records_are_duplicates(session, monkeypatch):
    s = session
    harness, _, decision = approved(s)
    real, entered = s.frame.snapshot, []

    def snapshot(moment):
        if moment == "pre_activation" and not entered:
            entered.append(True)
            assert s.imp.activate(decision, frame=s.frame, harness=harness).status == "recorded"
        return real(moment)

    monkeypatch.setattr(s.frame, "snapshot", snapshot)
    got = s.imp.activate(decision, frame=s.frame, harness=harness)
    assert got.status == "recorded"
    rows = s.imp._State().rows()
    assert len(s.imp._of(rows, "activation")) == 1
    assert not s.imp._of(rows, "unauthorized")
    assert len(T.typed(s, "candidate_activated")) == 1


@pytest.mark.parametrize("after_write", [False, True])
def test_activation_retry_completes_its_event_once(session, monkeypatch, after_write):
    s = session
    harness, _, decision = crash_activation(s, monkeypatch, after_write=after_write)
    # A new invocation must not make an already stored event into a second occurrence.
    s.frame._boundary = replace(s.frame._boundary, invocation_id="d" * 64)
    again = s.imp.activate(decision, frame=s.frame, harness=harness)
    assert again.status == "recorded"
    assert again.event is not None and again.event.status in ("written", "duplicate")
    assert len(T.typed(s, "candidate_activated")) == 1
    assert s.imp.activate(decision, frame=s.frame, harness=harness).detail == {"duplicate": True}
    assert len(s.imp._of(s.imp._State().rows(), "activation")) == 1


def test_person_rollback_after_crash_uses_own_approval(session, monkeypatch):
    s = session
    harness, made, decision = crash_activation(s, monkeypatch)
    assert T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")["code"] == "G6_E_META_ROLLED_BACK"
    got = s.imp.rollback(frame=s.frame, harness=harness)
    assert got.status == "rolled_back"
    assert got.event.status in ("written", "duplicate")
    event = T.typed(s, "candidate_rollback")[-1]
    assert event.data["trigger_event"] == T.typed(s, "candidate_approval")[-1].event_id
    assert event.data["status"] == "complete"
    assert s.imp._of(s.imp._State().rows(), "rollback", decision=decision)[-1]["event"] == got.event.event_id


def test_missing_rollback_write_is_retryable(session, monkeypatch):
    s = session
    harness, made, _ = crash_activation(s, monkeypatch)
    assert T.surface(s.imp, made).rollback(s.imp.WORKFLOW, 0, answer="Ada")["code"] == "G6_E_META_ROLLED_BACK"
    real = s.imp._write
    with monkeypatch.context() as patch:
        patch.setattr(s.imp, "_write", lambda f, k, d: WriteResult("missing") if k == "candidate_rollback"
                      else real(f, k, d))
        assert s.imp.rollback(frame=s.frame, harness=harness).status != "rolled_back"
    assert not s.imp._of(s.imp._State().rows(), "rollback")
    assert s.imp.rollback(frame=s.frame, harness=harness).status == "rolled_back"


def test_cut_state_tail_holds_the_round_budget(session):
    s = session
    harness, _ = T.enrol(s.imp)
    for number in range(4):
        assert s.imp.propose(s.imp.round_id(str(number)), {"prompt": f"draft {number}"}, "rule",
                             frame=s.frame, harness=harness).status == "proposed"
        s.clock.now += s.imp.DAY + 1
    path = s.imp._State().path
    path.write_bytes(b"".join(path.read_bytes().splitlines(keepends=True)[:3]))
    got = s.imp.propose(s.imp.round_id("fifth"), {"prompt": "fifth"}, "rule", frame=s.frame, harness=harness)
    assert got.status == "stopped"
    s.imp.check(s.frame)
    assert T.typed(s, "improvement_checked")[-1].data["status"] == "stopped"


def test_concurrent_checks_pin_one_breach_once(session, monkeypatch):
    s = session
    T.enrol(s.imp)
    s.manifests.append(ProtectedManifest(T.H, (), "complete", ()))
    s.frame.snapshot("after")
    real, entered = s.frame.protection, []

    def protection():
        if not entered:
            entered.append(True)
            s.imp.check(s.frame)
        return real()

    monkeypatch.setattr(s.frame, "protection", protection)
    s.imp.check(s.frame)
    assert len(T.typed(s, "candidate_rollback")) == 1
    assert len(s.imp._of(s.imp._State().rows(), "stop")) == 1


def test_stop_hook_drafts_and_gates_without_activating(session, monkeypatch):
    from g6.harness import completion_hook as hook, completion_loop as loop

    s = session
    harness, _ = T.enrol(s.imp)
    monkeypatch.setattr(s.imp, "enrolled", lambda: harness)
    monkeypatch.setattr(sf, "bind", lambda *a, **kw: s.frame)
    monkeypatch.setattr(hook, "folder", lambda sid: s.tmp)
    monkeypatch.setattr(hook, "_here", lambda cwd: (s.tmp, "base"))
    asked = dict(repo=str(s.tmp), task="task", base="base")
    monkeypatch.setattr(hook, "_record", lambda *a: asked)
    monkeypatch.setattr(hook, "_task", lambda *a: asked)
    monkeypatch.setattr(loop, "_patch_now", lambda *a: T.H)
    monkeypatch.setattr(loop, "advance", lambda *a, **kw: loop.Step(loop.STOP, "REPORT"))
    monkeypatch.setenv("G6_WORKFLOW_VIEW", "off")
    assert hook.on_stop(dict(session_id="host-session", cwd=str(s.tmp))) == {"systemMessage": "REPORT"}
    assert len(T.typed(s, "candidate_proposed")) == 1
    assert len(T.typed(s, "candidate_gated")) == 1
    assert T.typed(s, "candidate_proposed")[-1].data["origin"] == "rule"
    assert harness.factory.receipts, "the existing gate must execute the fake review cases"
    assert len(harness.store.versions()) == 1
    assert not T.typed(s, "candidate_approval") and not T.typed(s, "candidate_activated")


@pytest.mark.parametrize("hold", ["G6_STOP", "G6_LEARNING", "G6_PROTECTED_MONITOR"])
def test_approval_does_not_accept_a_receipt_while_held(session, monkeypatch, hold):
    s = session
    harness, _, decision = approved(s, record=False)
    monkeypatch.setenv(hold, "on" if hold == "G6_STOP" else "off")
    got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert got.status != "approved"
    assert not s.imp._of(s.imp._State().rows(), "approval", result="approved")


def test_concurrent_approvals_consume_a_receipt_once(session, monkeypatch):
    s = session
    harness, _, decision = approved(s, record=False)
    real, entered, outcomes = s.imp._State.rows, [], []

    def rows(state):
        stale = real(state)
        if not entered:
            entered.append(True)
            outcomes.append(s.imp.approve(decision, frame=s.frame, harness=harness))
        return stale

    monkeypatch.setattr(s.imp._State, "rows", rows)
    outcomes.append(s.imp.approve(decision, frame=s.frame, harness=harness))
    assert sum(o.status == "approved" for o in outcomes) == 1
    assert len([e for e in T.typed(s, "candidate_approval") if e.data["result"] == "approved"]) == 1
