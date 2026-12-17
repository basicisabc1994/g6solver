# SPDX-License-Identifier: Apache-2.0
"""Record before routing, and reject policy work completed after the deadline.

The schema-checked memory sink isolates routing from disk record permissions;
it does not establish durability of the real ledger.
"""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, session_frame, signal_admission, trained_route
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary

CELL = dict(language="python", ast_kind="function", test_loading="unknown", risk="medium", oracle_mask=0)
D = "d" * 64


def admission(digest):
    return signal_admission.Admission(
        True, "pass", signal="mode_policy", class_id="1" * 64, candidate_sha256=control.CANDIDATE,
        family="codex", policy_sha256=digest, dataset_sha256=D, calibration_sha256="4" * 64, n_correct=200)


@pytest.fixture
def mounted(monkeypatch, tmp_path):
    monkeypatch.delenv("G6_LEARNED_ROUTER", raising=False)
    cell = control_data.feature_cell(**CELL)
    registry = dict(version=1, schema_sha256=cell[1], cells=[dict(
        scope_id=cell[0], schema_sha256=cell[1], n=20, correct=18)])
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: registry)
    policy = dict(version=1, objective="cost_subject_to_catch_and_acceptance",
                  schema_sha256=cell[1], candidate_sha256=control.CANDIDATE, family="codex",
                  dataset_sha256=D, policy_version=3, trials=40, cells=[dict(
                      scope_id=cell[0], variants=[dict(variant_sha256="a" * 64, mode="slow",
                                                    eligible=True, cost=1.0)])])
    raw = json.dumps(policy).encode("utf-8")
    path = tmp_path / "policy.json"
    path.write_bytes(raw)
    held = admission(hashlib.sha256(raw).hexdigest())
    monkeypatch.setattr(control, "admission", lambda signal: held if signal == "mode_policy" else None)
    monkeypatch.setattr(trained_route, "source", lambda: path)
    stored = []

    def append(record, task, run, kind, *, data, session_id, phase, **kwargs):
        data = dict(data, w_version=1, session_id=session_id, phase=phase, seq=len(stored))
        bad = typed_schema.validate(kind, data)
        assert not bad, (kind, bad)
        ident = hashlib.sha256(str(len(stored)).encode()).hexdigest()
        # LEAD NOTE 2026-12-10 (w2b-p2-fu2, completion ruling 1): a stored stub record carries the task and run it
        # was written for, so the cold decision is G6's own attributed record and its review_invoked link is still
        # asserted; the unattributed no-link case is test_w2b_p2_fu2_repair2c.py::test_unattributed_cold_route_has_no_link.
        stored.append(SimpleNamespace(kind=kind, data=data, event_id=ident, task=task, run=run))
        return typed_writer.WriteResult("written", event_id=ident, seq=len(stored) - 1)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    boundary = EventBoundary(object(), "task", "run", "b" * 64, "repair")
    frame = SimpleNamespace(session_id=boundary.session_id, client="codex", _events=lambda: stored)

    def opened():
        with session_frame.use(frame):
            scope = session_frame.Review(boundary, "stop", "e" * 64, cell_inputs=CELL)
            scope.__enter__(readings_only=True)
            try:
                return scope.mode, trained_route.reply_fields(), list(stored)
            finally:
                scope.__exit__(None, None, None)

    return opened


def assert_default(opened, reason):
    mode, reply, stored = opened()
    assert mode == "fast", "a prerequisite failure or late policy must keep the default route"
    assert reply["mode_route"] == dict(router="cold_rule", mode="fast", reason=reason)
    selected, = [event for event in stored if event.kind == "mode_selected"]
    assert selected.data["router_kind"] == "cold_rule" and "policy_sha256" not in selected.data
    invoked, = [event for event in stored if event.kind == "review_invoked"]
    assert invoked.data["mode_event"] == selected.event_id
    return stored


@pytest.mark.parametrize("kind,reason", [("signal_calibration", "not_recorded"), ("routing_policy", "not_recorded")])
@pytest.mark.parametrize("status", ["missing", "off"])
def test_unstored_prerequisite_keeps_default_route(mounted, monkeypatch, kind, reason, status):
    append = typed_writer.append_typed

    def refuse(record, task, run, event_kind, **kwargs):
        if event_kind == kind:
            return typed_writer.WriteResult(status, missing=("append_failed",) if status == "missing" else ())
        return append(record, task, run, event_kind, **kwargs)

    monkeypatch.setattr(typed_writer, "append_typed", refuse)
    stored = assert_default(mounted, reason)
    assert not [event for event in stored if event.kind == kind]


@pytest.mark.parametrize("status", ["missing", "off"])
def test_helper_rejects_unstored_calibration(monkeypatch, status):
    held = admission("2" * 64)
    monkeypatch.setattr(control, "admission", lambda signal: held)
    monkeypatch.setattr(typed_writer, "append_typed", lambda *args, **kwargs: typed_writer.WriteResult(status))
    boundary = EventBoundary(None, "task", "run", "b" * 64, "repair")
    assert control._admitted(boundary, "mode_policy", "2" * 64, "codex") is None


def test_helper_without_artifact_cannot_admit(monkeypatch):
    monkeypatch.setattr(control, "admission", lambda signal: admission("2" * 64))
    boundary = EventBoundary(None, "task", "run", "b" * 64, "repair")
    assert control._admitted(boundary, "mode_policy", "", "codex") is None


@pytest.mark.parametrize("stage", ["decode", "validation"])
def test_late_policy_keeps_default_route_with_deadline(mounted, monkeypatch, stage):
    now = [0.0]
    read = trained_route.read
    name = "json_value" if stage == "decode" else "valid"
    operation = getattr(trained_route, name)

    def late(*args, **kwargs):
        value = operation(*args, **kwargs)
        now[0] = 1.5
        return value

    monkeypatch.setattr(trained_route, name, late)
    monkeypatch.setattr(trained_route, "read", lambda path: read(path, clock=lambda: now[0]))
    stored = assert_default(mounted, "deadline")
    assert not [event for event in stored if event.kind in ("signal_calibration", "routing_policy")]
