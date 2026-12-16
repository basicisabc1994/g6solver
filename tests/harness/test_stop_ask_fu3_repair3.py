# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 3: complete intent admission and cost-free, persistent Stop refusal.

LEAD NOTE 2026-12-09 (w2b fu3 repair 3, RED ruling): 217 nodes of test_intent_schema_refuses_without_any_write
are PRESERVATION CONTROLS, not repair evidence; their damaged intents were already refused at the base (9d4c4930)
and they guard that no admission is weakened. The repair's evidence is the nine nodes that fail at the base:
the [boundary.{project,task,run,session_id,phase}-null] schema cases, test_refused_stop_spends_no_allowance and
test_refusal_stays_terminal_until_operator_reconciles[no-review, review, withdrawn], together with the eight
tests/_review_w2bfu3r2 nodes (null boundary x5, refused Stop x3).
"""
import json
import shutil
import threading
from types import SimpleNamespace

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair1 import evidence, send
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

H = "a" * 64
REFUSED = "question_recovery_refused"
OLD = b'{ "used": 1, "extra": [7] }\n'


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.fixture
def attributed_sink(sink):
    boundary, rows = sink
    boundary.record = SimpleNamespace(project="b" * 64)
    boundary.run = "c" * 64
    boundary.phase = "repair"
    boundary.invocation_id = None
    return boundary, rows


@pytest.fixture
def real_sink(tmp_path, monkeypatch):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord("b" * 64)
    run = record.start_run("c" * 64, "tool_calls", "repair3", baseline_sha256=H)
    boundary = EventBoundary(record, "c" * 64, run, "d" * 64, "repair")
    return boundary, lambda: record.events(task=boundary.task)


def suspended(folder, boundary, monkeypatch):
    (folder / qt.SLOTS).write_bytes(OLD)
    with monkeypatch.context() as fault:
        fault.setattr(threading.Thread, "start", lambda worker: (_ for _ in ()).throw(RuntimeError()))
        fault.setattr(qt, "_recover_start", lambda path: None)
        assert send(boundary, folder).status == "unavailable"
    qt._START_BOUNDARIES.pop(folder / qt.SLOTS, None)
    return folder / (qt.SLOTS + ".intent")


# Nullable values have explicit semantic meanings: no prior owner, no invocation.
# Every other required field rejects null, missing and the wrong JSON types.
REQUIRED = {
    "version": int, "request_id": str, "owner": dict, "ledger": str, "ledger_id": dict,
    "reservation": dict, "backup": str, "generation": int, "absent": bool,
    "restore_sha256": str, "boundary": dict, "channel": str, "reason": str,
    "published": bool, "dispatch_event": str, "step": str,
    **{f"boundary.{key}": str for key in ("project", "task", "run", "session_id", "phase")},
    **{f"owner.{key}": str for key in ("request_id", "nonce")},
    **{f"ledger_id.{key}": str for key in ("path_sha256", "record_id")},
    "reservation.used": int, "reservation.generation": int, "reservation.record_id": str,
}
BAD = {str: [0, True, 1.0, [], {}], int: [True, 1.0, "1", [], {}],
       bool: [0, 1.0, "true", [], {}], dict: [0, True, 1.0, "", []]}
MATRIX = [(field, damage, value) for field, kind in REQUIRED.items()
          for damage, value in [("missing", None), ("null", None),
                                *[(f"type-{i}", value) for i, value in enumerate(BAD[kind])]]]
MATRIX += [(field, damage, value) for field, kind in (("prior_owner", dict), ("boundary.invocation_id", str))
           for damage, value in [("missing", None),
                                 *[(f"type-{i}", value) for i, value in enumerate(BAD[kind])]]]
MATRIX += [(f"prior_owner.{key}", damage, value) for key in ("request_id", "nonce")
           for damage, value in [("missing", None), ("null", None),
                                 *[(f"type-{i}", value) for i, value in enumerate(BAD[str])]]]


@pytest.mark.parametrize("field,damage,value", MATRIX,
                         ids=[f"{field}-{damage}" for field, damage, _ in MATRIX])
def test_intent_schema_refuses_without_any_write(tmp_path, real_sink, monkeypatch, field, damage, value):
    boundary, rows = real_sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    path = suspended(tmp_path, boundary, monkeypatch)
    intent = json.loads(path.read_bytes())
    keys = field.split(".")
    if keys[0] == "prior_owner" and len(keys) == 2:
        intent["prior_owner"] = dict(intent["owner"])
    target = intent if len(keys) == 1 else intent[keys[0]]
    if damage == "missing":
        target.pop(keys[-1])
    else:
        target[keys[-1]] = value
    path.write_bytes(json.dumps(intent).encode())
    before, count = evidence(tmp_path), len(rows())
    assert send(boundary, tmp_path).result == REFUSED
    assert qt.checkpoint(boundary, tmp_path, H) == REFUSED
    assert evidence(tmp_path) == before
    assert len(rows()) == count and not respondent.calls


def refused_session(folder, boundary, monkeypatch):
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    path = suspended(folder, boundary, monkeypatch)
    intent = json.loads(path.read_bytes())
    intent["owner"] = None
    path.write_bytes(json.dumps(intent).encode())
    return respondent


def test_refused_stop_spends_no_allowance(tmp_path, attributed_sink, monkeypatch):
    respondent = refused_session(tmp_path, attributed_sink[0], monkeypatch)
    pending_stop(tmp_path, attributed_sink[0], monkeypatch)
    loop._save(tmp_path, {"check_repairs": 1, "done": True, "reviewed": "f" * 64, "started": 1.0,
                          "code": "", "ending": ""})
    before, count, held = evidence(tmp_path), len(attributed_sink[1]), loop._load(tmp_path)
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (result.action, result.code) == (loop.STOP, REFUSED)
    assert loop._load(tmp_path) == held
    assert control._load(tmp_path)["used"] == 0
    assert evidence(tmp_path) == before and len(attributed_sink[1]) == count and not respondent.calls


@pytest.mark.parametrize("later", ["no-review", "review", "withdrawn"])
def test_refusal_stays_terminal_until_operator_reconciles(tmp_path, attributed_sink, monkeypatch, later):
    respondent = refused_session(tmp_path, attributed_sink[0], monkeypatch)
    pending_stop(tmp_path, attributed_sink[0], monkeypatch)
    before, count = evidence(tmp_path), len(attributed_sink[1])
    first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (first.action, first.code) == (loop.STOP, REFUSED)
    if later == "no-review":
        monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    elif later == "withdrawn":
        pending_stop(tmp_path, attributed_sink[0], monkeypatch, withdraw_at="before-stop")
    for _ in range(loop.MAX_REPAIRS + 2):
        result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
        assert (result.action, result.code) == (loop.STOP, REFUSED)
        assert loop._load(tmp_path).get("check_repairs", 0) == 0
        assert control._load(tmp_path)["used"] == 0
        assert evidence(tmp_path) == before and len(attributed_sink[1]) == count
    assert not respondent.calls

    # Operator step: archive evidence, reconcile the primary preserving spent
    # slots, then remove only the reconciled sidecars. Control state stays put.
    session_files = list(tmp_path.iterdir())
    archive = tmp_path / "archived-session"
    archive.mkdir()
    for source in session_files:
        if source.is_dir():
            shutil.copytree(source, archive / source.name)
        else:
            shutil.copyfile(source, archive / source.name)
    primary = (tmp_path / qt.SLOTS).read_bytes()
    assert json.loads(primary)["used"] == 2  # reconciliation retains the reserved/spent slot
    for name in before:
        if name != qt.SLOTS:
            (tmp_path / name).unlink()
    assert (tmp_path / qt.SLOTS).read_bytes() == primary
    monkeypatch.setattr(loop, "_advance", lambda *args: loop.Step(loop.STOP, "report"))
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert result.action == loop.STOP and result.code != REFUSED
    qt.mount(respondent)
    pending_stop(tmp_path, attributed_sink[0], monkeypatch)
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert result.action == loop.CONTINUE
    assert loop._load(tmp_path)["check_repairs"] == 1
    assert control._load(tmp_path)["used"] == 1 and len(respondent.calls) == 1
    assert [row.data["action"] for row in attributed_sink[1][count:] if row.kind == "control_decision"] == ["ask"]
