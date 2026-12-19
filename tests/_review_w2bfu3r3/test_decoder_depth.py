"""Review 3 of w2b fu3: recovery admission and sticky Stop refusal against over-deep JSON evidence.

owned_by() decodes every sidecar and the primary with json.loads and catches only ValueError and
UnicodeError. A sidecar or primary nested past the decoder's depth raises RecursionError, which no
admission caller (_slots, _blocked_recovery, _recover_start, _question_recovery_refused, advance)
catches. Same-process helpers only; nothing here sends, calls a model or touches the network.
"""
import json
import threading

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
REFUSED = "question_recovery_refused"
OLD = b'{ "used": 1, "extra": [7] }\n'
DEEP = b"[" * 200000 + b"]" * 200000          # past the json decoder's recursion limit
SIDECARS = {"intent": ".intent", "state": ".state", "marker": ".restore.state", "backup": ".restore"}


def send(boundary, folder):
    return qt.dispatch(boundary, folder, "inert", candidate_event=H, pre_checkpoint_sha256=H)


def evidence(folder):
    return {p.name: p.read_bytes() for p in folder.iterdir() if p.name.startswith(qt.SLOTS)}


def decisions(rows, start=0):
    return [row for row in rows[start:] if row.kind == "control_decision"]


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.fixture
def attributed(sink):  # noqa: F811
    boundary, rows = sink
    boundary.record = type("Record", (), {"project": "b" * 64})()
    boundary.run = "c" * 64
    boundary.phase = "repair"
    boundary.invocation_id = None
    return boundary, rows


def suspended(folder, boundary, monkeypatch):
    """A real failed start whose intent is retained (recovery suspended), as the repair-3 tests build it."""
    (folder / qt.SLOTS).write_bytes(OLD)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, folder).status == "unavailable"
    qt._START_BOUNDARIES.pop(folder / qt.SLOTS, None)
    return folder / (qt.SLOTS + ".intent")


# S1: a malformed (over-deep) sidecar is refused with the stable code, nothing written, sent or recorded.
@pytest.mark.parametrize("kind", sorted(SIDECARS))
def test_deep_sidecar_is_refused_with_the_stable_code(tmp_path, attributed, monkeypatch, kind):
    boundary, rows = attributed
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    if kind == "intent":
        suspended(tmp_path, boundary, monkeypatch)
    else:
        (tmp_path / qt.SLOTS).write_bytes(OLD)
    (tmp_path / (qt.SLOTS + SIDECARS[kind])).write_bytes(DEEP)
    before, count = evidence(tmp_path), len(rows)
    try:
        result = send(boundary, tmp_path).result
    except RecursionError:
        result = "RecursionError raised out of dispatch"
    assert result == REFUSED
    try:
        status = qt.checkpoint(boundary, tmp_path, H)
    except RecursionError:
        status = "RecursionError raised out of checkpoint"
    assert status == REFUSED
    assert evidence(tmp_path) == before and len(rows) == count and not respondent.calls


# S2: the first Stop over that evidence is a refusal: stable code, nothing spent, no control_decision.
def test_deep_intent_stop_refuses_without_decision(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    suspended(tmp_path, boundary, monkeypatch).write_bytes(DEEP)
    pending_stop(tmp_path, boundary, monkeypatch)
    loop._save(tmp_path, {"check_repairs": 1})
    before, count, held = evidence(tmp_path), len(rows), loop._load(tmp_path)
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (result.action, result.code) == (loop.STOP, REFUSED), (
        f"result={result}; control={control._load(tmp_path)}; decisions={[r.data for r in decisions(rows, count)]}")
    assert not decisions(rows, count)
    assert loop._load(tmp_path) == held and control._load(tmp_path).get("used", 0) == 0
    assert evidence(tmp_path) == before and not respondent.calls


# S2 stickiness: a refused session whose retained evidence is (or becomes) over-deep keeps refusing;
# the Stop hook returns the stable code instead of raising out of advance().
def test_sticky_refusal_with_deep_evidence_returns_the_code(tmp_path, attributed, monkeypatch):
    boundary, rows = attributed
    qt.mount(Respondent(qt.Reply("not_stated")))
    path = suspended(tmp_path, boundary, monkeypatch)
    intent = json.loads(path.read_bytes())
    intent["owner"] = None
    path.write_bytes(json.dumps(intent).encode())
    pending_stop(tmp_path, boundary, monkeypatch)
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (first.action, first.code) == (loop.STOP, REFUSED)
    path.write_bytes(DEEP)
    before, count = evidence(tmp_path), len(rows)
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    try:
        second = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    except RecursionError:
        second = "RecursionError raised out of advance()"
    assert getattr(second, "code", second) == REFUSED
    assert evidence(tmp_path) == before and len(rows) == count


# Preserved guarantee (cap_refused): an unparseable primary gives no further slot and records cap_refused.
# The invalid-JSON control passes; the over-deep primary takes the same contract.
@pytest.mark.parametrize("primary", [b"{", DEEP], ids=["invalid-control", "deep"])
def test_unparseable_primary_records_cap_refused(tmp_path, attributed, monkeypatch, primary):
    boundary, rows = attributed
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    (tmp_path / qt.SLOTS).write_bytes(primary)
    try:
        status = send(boundary, tmp_path).status
    except RecursionError:
        status = "RecursionError raised out of dispatch"
    assert status == "cap_refused"
    assert [r.data.get("status") for r in rows if r.kind == "question_dispatched"] == ["cap_refused"]
    assert (tmp_path / qt.SLOTS).read_bytes() == primary and not respondent.calls
