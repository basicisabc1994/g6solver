"""Separately establish whether the shared admission helper's weakness predates part 2."""
from g6.harness import control, signal_admission
from g6.harness.workflow.typed_writer import WriteResult
from g6.harness.workflow_boundary import EventBoundary


def test_admitted_helper_does_not_return_success_when_calibration_record_is_refused(monkeypatch):
    admission = signal_admission.Admission(
        True, "pass", signal="mode_policy", class_id="1" * 64,
        candidate_sha256=control.CANDIDATE, family="codex", policy_sha256="2" * 64,
        dataset_sha256="3" * 64, calibration_sha256="4" * 64, n_correct=200)
    monkeypatch.setattr(control, "admission", lambda signal: admission)
    refused = []

    def append(*args, **kwargs):
        refused.append(True)
        return WriteResult("missing", missing=("append_failed",))

    monkeypatch.setattr(signal_admission.typed_writer, "append_typed", append)
    boundary = EventBoundary(None, "task", "run", "b" * 64, "repair")
    result = control._admitted(boundary, "mode_policy", "2" * 64, "codex")
    assert refused
    assert result is None, "_admitted returned a passing admission although signal_calibration was not stored"
