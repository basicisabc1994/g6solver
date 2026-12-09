"""Consumer tests over a real typed record under the test's own folder.

The disk-backed integration tests are retained in test_review.py. This suite runs
the real read, admission, _control, Review, budgets and reply adapter, opening the
Review directly on a bound frame instead of through control.reviewing.
"""
from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest

from g6.harness import control, control_data, session_frame, signal_admission
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary
from tests._review_w2bp2r1 import test_review as checks
from tests.harness.test_patch_review import _git

# Run exactly the same assertions against the accessible sink.
for _name in dir(checks):
    if _name.startswith("test_") and _name != "test_disk_record_can_bind_in_this_sandbox":
        globals()[_name] = getattr(checks, _name)


def _mounter(monkeypatch, tmp_path):
    router = checks.trained_route
    monkeypatch.delenv("G6_LEARNED_ROUTER", raising=False)
    cell = control_data.feature_cell(**checks.CELL)
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: checks.scope_table(cell))

    def mount(found=None, *, raw=None, admission_changes=None, rejected=False):
        data = raw if raw is not None else json.dumps(checks.policy() if found is None else found).encode()
        path = tmp_path / "policy.json"
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        expected = signal_admission.Expected("mode_policy", "1" * 64, control.CANDIDATE, "codex", digest, checks.D)
        if admission_changes:
            from dataclasses import replace
            expected = replace(expected, **admission_changes)
        k = 200 if rejected else 0
        row = dict(vars(expected), n_correct=200, false_declines=k, observed_rate=k / 200,
                   wilson_upper=signal_admission._wilson_upper(k, 200))
        calibration = tmp_path / "calibration.json"
        calibration.write_text(json.dumps(dict(version=1, classes=[row])), encoding="utf-8")
        held = signal_admission.load(calibration, expected=expected)
        assert held.admitted is (not rejected), held
        monkeypatch.setattr(control, "admission", lambda signal: held if signal == "mode_policy" else None)
        monkeypatch.setattr(router, "source", lambda: path)
        return path, digest

    return router, mount


def _open(router, frame, boundary, read):
    with session_frame.use(frame):
        scope = session_frame.Review(boundary, "stop", "e" * 64, cell_inputs=checks.CELL)
        scope.__enter__(readings_only=True)
        try:
            reply = router.reply_fields() if router is not None else {}
            return scope.mode, reply, read(), scope
        finally:
            scope.__exit__(None, None, None)


@pytest.fixture
def mounted(monkeypatch, tmp_path):
    # LEAD NOTE 2026-12-09 (w2b-p2-fu, review-1 consumer fixture): the record is now real and read back by id.
    # Events are written by the production typed writer (EventBoundary.write -> typed_writer.append_typed) into a
    # ProjectRecord under this test's G6_HOME, on a frame session_frame.bind opens; they are read back through the
    # same record (Frame._events, and trained_route._recorded's boundary.record.events for the calibration). The old
    # object() record with a monkeypatched writer could not read calibration back after fu repair 1; that case is
    # kept as test_object_record_cannot_read_back_calibration. The inherited assertions are unchanged.
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    router, mount = _mounter(monkeypatch, tmp_path)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    frame = session_frame.bind("consumer", repo, checks.TASK, "HEAD", client="codex", phase="repair")
    assert frame is not None, "no workflow record could be bound under the test's own folder"
    assert isinstance(frame.boundary.record, session_frame.record.ProjectRecord)

    def opened():
        return _open(router, frame, frame.boundary, lambda: checks.events(frame))

    return SimpleNamespace(mount=mount, opened=opened, frame=frame)


@checks.trained_only
def test_object_record_cannot_read_back_calibration(monkeypatch, tmp_path):
    """Writes acknowledged by a sink whose record cannot be read back never route by the trained policy."""
    router, mount = _mounter(monkeypatch, tmp_path)
    stored = []

    def append(record, task, run, kind, *, data, session_id, phase, **kwargs):
        data = dict(data, w_version=1, session_id=session_id, phase=phase, seq=len(stored))
        bad = typed_schema.validate(kind, data)
        if bad:
            return typed_writer.WriteResult("missing", missing=bad)
        ident = hashlib.sha256(str(len(stored)).encode()).hexdigest()
        stored.append(SimpleNamespace(kind=kind, data=data, event_id=ident))
        return typed_writer.WriteResult("written", event_id=ident, seq=len(stored) - 1)

    monkeypatch.setattr(typed_writer, "append_typed", append)
    boundary = EventBoundary(object(), "task", "run", "b" * 64, "repair")
    frame = SimpleNamespace(session_id=boundary.session_id, client="codex", _events=lambda: stored)
    mount()
    _, reply, held, _ = _open(router, frame, boundary, lambda: list(stored))
    assert reply["mode_route"] == {"router": "cold_rule", "mode": "fast", "reason": "not_recorded"}
    assert checks.of(held, "signal_calibration"), "the calibration write was not acknowledged"
    assert not [e for e in checks.of(held, "mode_selected") if e.data["router_kind"] == "trained"]
