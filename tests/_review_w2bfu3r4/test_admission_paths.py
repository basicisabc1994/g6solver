"""Review 4 of w2b fu3: controls for S1 (extra keys, partial admission, read paths) and S2 Stop paths.

Each damaged set must be refused by dispatch, checkpoint and the status read (qt.used) with every
evidence byte unchanged, no event and no send. Each refused Stop path must spend nothing and leave no
control_decision. Same-process helpers only; no model, no network.
"""
import json

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests._review_w2bfu3r4.conftest import H, REFUSED, evidence, malformed, send, suspended
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401


@pytest.fixture
def real_sink(tmp_path, monkeypatch):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord("b" * 64)
    run = record.start_run("c" * 64, "tool_calls", "fu3-r4", baseline_sha256=H)
    boundary = EventBoundary(record, "c" * 64, run, "d" * 64, "repair")
    return boundary, lambda: record.events(task=boundary.task)


@pytest.fixture
def attributed(sink):  # noqa: F811
    boundary, rows = sink
    boundary.record = type("Record", (), {"project": "b" * 64})()
    boundary.run = "c" * 64
    boundary.phase = "repair"
    boundary.invocation_id = None
    return boundary, rows


def _intent(edit):
    def damage(folder):
        path = folder / (qt.SLOTS + ".intent")
        intent = json.loads(path.read_bytes())
        edit(intent)
        path.write_bytes(json.dumps(intent).encode())
    return damage


def _sidecar(suffix, edit):
    def damage(folder):
        path = folder / (qt.SLOTS + suffix)
        record = json.loads(path.read_bytes())
        edit(record)
        path.write_bytes(json.dumps(record).encode())
    return damage


DAMAGE = {
    "intent-extra-top": _intent(lambda i: i.update(x=1)),
    "intent-owner-extra": _intent(lambda i: i["owner"].update(x=H)),
    "intent-ledger_id-extra": _intent(lambda i: i["ledger_id"].update(x=H)),
    "intent-boundary-extra": _intent(lambda i: i["boundary"].update(x="")),
    "intent-prior_owner-extra": _intent(lambda i: i.update(prior_owner=dict(i["owner"], x=H))),
    "intent-version-2": _intent(lambda i: i.update(version=2)),
    "intent-reservation-used-0": _intent(lambda i: i["reservation"].update(used=0)),
    "intent-reservation-used-over-cap": _intent(lambda i: i["reservation"].update(used=qt.MAX_QUESTIONS + 1)),
    "intent-reservation-record_id-missing": _intent(lambda i: i["reservation"].pop("record_id")),
    "intent-owner-uppercase": _intent(lambda i: i["owner"].update(nonce=i["owner"]["nonce"].upper())),
    "intent-step-unknown": _intent(lambda i: i.update(step="sending")),
    "marker-rollback-str": _sidecar(".restore.state", lambda m: m.update(rollback="yes")),
    "marker-owner-null": _sidecar(".restore.state", lambda m: m.update(owner=None)),
    "backup-payload-nonhex": _sidecar(".restore", lambda b: b.update(payload="zz")),
    "backup-generation-bool": _sidecar(".restore", lambda b: b.update(generation=True)),
    "state-owner-extra": _sidecar(".state", lambda s: s.update(owner=dict(s["owner"], x=H))),
}


@pytest.mark.parametrize("damage", sorted(DAMAGE))
def test_control_damaged_set_refused_on_every_read_path_without_effects(tmp_path, real_sink, monkeypatch, damage):
    boundary, rows = real_sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    suspended(tmp_path, boundary, monkeypatch)
    names = sorted(evidence(tmp_path))
    assert all(qt.SLOTS + suffix in names for suffix in (".intent", ".state", ".restore", ".restore.state")), names
    DAMAGE[damage](tmp_path)
    before, count = evidence(tmp_path), len(rows())
    status = qt.used(tmp_path)                              # status read: nothing touched
    assert send(boundary, tmp_path).result == REFUSED
    assert qt.checkpoint(boundary, tmp_path, H) == REFUSED
    assert qt.used(tmp_path) == status
    assert evidence(tmp_path) == before and len(rows()) == count and not respondent.calls


def _no_spend(folder, rows, count, held):
    assert loop._load(folder) == held
    assert control._load(folder).get("used", 0) == 0
    assert not [r for r in rows[count:] if r.kind == "control_decision"]


def test_control_first_refused_stop_with_a_defer_decision_spends_nothing(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    qt.mount(Respondent(qt.Reply("not_stated")))
    malformed(tmp_path, boundary, monkeypatch)
    pending_stop(tmp_path, boundary, monkeypatch)
    real = loop._advance

    def defer(*args):
        step = real(*args)
        state = control._load(tmp_path)
        state["action"] = state["decided"]["action"] = "defer"
        control._save(tmp_path, state)
        return step

    monkeypatch.setattr(loop, "_advance", defer)
    held, count = loop._load(tmp_path), len(rows)
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (first.action, first.code) == (loop.STOP, REFUSED)
    _no_spend(tmp_path, rows, count, held)


def test_control_first_refused_stop_without_a_frame_spends_nothing(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    qt.mount(Respondent(qt.Reply("not_stated")))
    malformed(tmp_path, boundary, monkeypatch)
    pending_stop(tmp_path, boundary, monkeypatch)
    monkeypatch.setattr(control, "_frame", lambda: None)
    held, count = loop._load(tmp_path), len(rows)
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (first.action, first.code) == (loop.STOP, REFUSED)
    _no_spend(tmp_path, rows, count, held)


def test_control_refused_session_repair_step_is_refused_and_spends_nothing(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    qt.mount(Respondent(qt.Reply("not_stated")))
    malformed(tmp_path, boundary, monkeypatch)
    pending_stop(tmp_path, boundary, monkeypatch)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == REFUSED
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.CONTINUE, "repair"))
    held, count, before = loop._load(tmp_path), len(rows), evidence(tmp_path)
    for _ in range(3):
        step = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        assert (step.action, step.code) == (loop.STOP, REFUSED)
    _no_spend(tmp_path, rows, count, held)
    assert evidence(tmp_path) == before
    # Read paths on a refused session change neither the evidence nor the sticky status.
    status = qt.used(tmp_path)
    assert qt.checkpoint(boundary, tmp_path, H) == REFUSED
    assert qt.used(tmp_path) == status and evidence(tmp_path) == before
    assert control._load(tmp_path)["status"] == REFUSED
