# Review 4 of W4a (67e74604), part 2. Self-contained: temporary G6_HOME only, no real scan (Frame._scan replaced).
import importlib
import json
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


def bind(host="HOST-R4", task="TASK-R4"):
    frame = sf().bind(host, TREE, task, "base", client="codex", phase="repair", attachments=())
    assert frame is not None, "fixture: the real workflow binding failed"
    return frame


def manifest(sha=J):
    from g6.harness.protected_inventory import ManifestEntry, ProtectedManifest
    return ProtectedManifest(H, (ManifestEntry("g6/pinned.py", 0o100644, 4, sha),), "complete")


def _scans(monkeypatch, value):
    box = {"value": value}
    monkeypatch.setattr(sf().Frame, "_scan", lambda self: box["value"])
    return box


def _fail_next_snapshot_write(monkeypatch):
    module = sf()
    real, failed = module.write, []

    def flaky(boundary, kind, data, **kw):
        if kind == "protected_snapshot" and not failed:
            failed.append(1)
            return module.WriteResult("missing", missing=("append_failed",))
        return real(boundary, kind, data, **kw)

    monkeypatch.setattr(module, "write", flaky)
    return lambda: monkeypatch.setattr(module, "write", real)


def test_ok_limit_clause_save_of_hold_fails_kept_only_in_that_process(home, monkeypatch):
    # Contract line 207, second clause: "if the save of that hold also fails, the hold is kept only in the process
    # that saw the drift". Observed true; the next successful save of that process writes it.
    box = _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    box["value"] = manifest(K)
    real = type(first)._persist
    calls = []

    def failing(self):
        if self is first and len(calls) < 3:
            calls.append(1)
            raise OSError("simulated save failure")
        return real(self)

    monkeypatch.setattr(type(first), "_persist", failing)
    restore = _fail_next_snapshot_write(monkeypatch)
    assert first.snapshot("after").snapshot.status == "missing"
    restore()
    assert calls == [1, 1, 1] and first._held is True
    assert json.loads(first._state_path().read_bytes())["held"] is False
    box["value"] = manifest(J)
    assert first.learning_allowed() is False
    assert bind().learning_allowed() is True                 # the next process does not see the hold
    first.snapshot("after")                                  # the drifting process saves again
    assert json.loads(first._state_path().read_bytes())["held"] is True
    assert bind().learning_allowed() is False


@pytest.mark.parametrize("recorded", [False, True], ids=["unstored-drift", "recorded-drift"])
def test_r4_3_hook_of_the_same_session_in_another_project_takes_its_own_baseline_as_the_limit_states(
        home, monkeypatch, recorded):
    # LEAD NOTE 2026-12-01 (ruling R4-3, a stated limit the owner may overturn): the hold is kept per project and
    # session; a hook of the same host session bound to another project takes its own baseline and can learn.
    # Contract line 206: "Nothing a hook, a task text, a run or a process of the same session does lifts it".
    # The protected set is G6's installation, not the repository; a second project of the same host session (for
    # example a second worktree of one repository: record.project_id) is bound here through its identities.
    from g6.harness.workflow import adapters
    box = _scans(monkeypatch, manifest(J))
    first = bind()
    assert first.snapshot("before").snapshot.status == "written"
    box["value"] = manifest(K)
    if recorded:
        assert first.snapshot("after").breach is not None
    else:
        restore = _fail_next_snapshot_write(monkeypatch)
        assert first.snapshot("after").snapshot.status == "missing"
        restore()
        assert json.loads(first._state_path().read_bytes())["held"] is True
    box["value"] = manifest(J)                               # the bytes are put back
    assert bind().learning_allowed() is False                # control: the same project stays held
    real = adapters.identities
    monkeypatch.setattr(adapters, "identities", lambda repo, task: ("e" * 64, real(repo, task)[1]))
    other = bind()                                           # the same host session, another project
    assert other.session_id == first.session_id
    other.snapshot("before")
    assert other.learning_allowed() is True, "the other project's hook did not take its own baseline"
    contract = " ".join((TREE / "docs/product_global_specs/w4_frame_contract.md").read_text(encoding="utf-8").split())
    assert ("Limit: the hold is kept per project and session: a hook of the same host session bound to another "
            "project (another repository, or another worktree of one) takes its own baseline and can learn.") in contract
