# Review 2 of W4a (125ae89a). Self-contained: temporary G6_HOME only, no real scan.
import importlib
from pathlib import Path

import pytest

H = "a" * 64
J = "b" * 64
K = "c" * 64
TREE = Path(__file__).resolve().parents[2]


def sf():
    return importlib.import_module("g6.harness.session_frame")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.delenv("G6_PROTECTED_MONITOR", raising=False)
    monkeypatch.delenv("G6_LEARNING", raising=False)
    return tmp_path


def bind(host="HOST-R2", task="TASK-R2"):
    frame = sf().bind(host, TREE, task, "base", client="codex", phase="repair", attachments=())
    assert frame is not None
    return frame


def events(frame, kind=None):
    found = [e for e in frame._events()]
    return [e for e in found if kind is None or e.kind == kind]


def manifest(sha=J):
    from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest
    return ProtectedManifest(H, (ManifestEntry("g6/pinned.py", 0o100644, 4, sha),), "complete")


# ---------------------------------------------------------------- R2-1: same occurrence id, nested entries

def test_r2_1_close_is_refused_while_the_outer_entry_of_one_occurrence_is_active(home):
    frame = bind()
    with frame.entry("stop", H, J, occurrence_id=K) as outer:
        with frame.entry("stop", H, J, occurrence_id=K):
            pass
        # The outer entry is still active: its finish must not be lost to a close.
        closed = frame.close()
        assert closed.status == "missing", "close was written while the outer entry was active"
    # LEAD NOTE 2026-12-01 (standing ruling D-5 of review 1: an entry given a host occurrence id derives its
    # invocation id from it, and a replayed entry's second run stores no second pair): the inner entry stored this
    # occurrence's finish; the outer finish (another elapsed time) is refused as a retry mismatch, and the
    # occurrence's finish is not lost: exactly one finish is held for it.
    assert outer.finish is not None
    assert (outer.finish.status, outer.finish.missing) == ("missing", ("retry_mismatch",)), outer.finish
    assert len(events(frame, "entry_finished")) == 1


def test_r2_1_invocation_id_is_kept_after_a_nested_entry_of_one_occurrence(home):
    frame = bind()
    with frame.entry("stop", H, J, occurrence_id=K):
        held = frame.boundary.invocation_id
        with frame.entry("stop", H, J, occurrence_id=K):
            pass
        assert frame.boundary.invocation_id == held


def test_r2_1_control_nested_entries_without_occurrence_keep_close_refused(home):
    frame = bind()
    with frame.entry("stop", H, J) as outer:
        held = frame.boundary.invocation_id
        with frame.entry("stop", H, J):
            pass
        assert frame.boundary.invocation_id == held
        assert frame.close().status == "missing"
    assert outer.finish.status == "written"
    assert frame.close().status == "written"


# ---------------------------------------------------------------- R2-2: drift compared with an unstored snapshot

def _drift_run(monkeypatch, fail_after):
    module = sf()
    scans = {"value": manifest(J)}
    monkeypatch.setattr(module.Frame, "_scan", lambda self: scans["value"])
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    scans["value"] = manifest(K)                      # the protected bytes change
    real = module.write
    if fail_after:
        failed = []

        def flaky(boundary, kind, data, **kw):
            if kind == "protected_snapshot" and not failed:
                failed.append(1)
                return module.WriteResult("missing", missing=("append_failed",))
            return real(boundary, kind, data, **kw)
        monkeypatch.setattr(module, "write", flaky)
    seen = first.snapshot("after")
    monkeypatch.setattr(module, "write", real)
    later = bind()                                    # the next hook of the same session
    later.snapshot("after")
    stored = events(later, "protected_snapshot")
    breaches = [e for e in events(later, "protected_breach") if e.data["action"] == "stop_improvement"]
    return seen, stored, breaches, later


def test_r2_2_a_drift_whose_snapshot_was_not_stored_is_recorded_by_the_next_snapshot(home, monkeypatch):
    seen, stored, breaches, later = _drift_run(monkeypatch, fail_after=True)
    assert seen.snapshot.status == "missing"
    # The record holds the baseline (J) and a later snapshot of other bytes (K).
    assert {e.data["manifest_sha256"] for e in stored} == {manifest(J).sha256, manifest(K).sha256}
    last = max(stored, key=lambda e: e.data["seq"])
    assert (last.data["status"], len(breaches)) == ("changed", 1), (
        "stored snapshots differ from the baseline, yet none is 'changed' and no stop_improvement breach exists")


def test_r2_2_control_the_drift_is_recorded_once_when_the_write_succeeds(home, monkeypatch):
    seen, stored, breaches, later = _drift_run(monkeypatch, fail_after=False)
    assert seen.snapshot.status == "written" and seen.breach is not None
    assert len(breaches) == 1
    assert later.learning_allowed() is False


def test_r2_2_control_learning_stays_held_after_the_unstored_drift(home, monkeypatch):
    seen, stored, breaches, later = _drift_run(monkeypatch, fail_after=True)
    assert later.learning_allowed() is False
