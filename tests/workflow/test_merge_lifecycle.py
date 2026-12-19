"""Both cleanup identities retain the release candidate's deletion-lock guarantees."""
from contextlib import nullcontext
from types import SimpleNamespace

from g6.harness.workflow import lifecycle, record
from tests.workflow.kit import PROJECT, T0


def test_single_record_incomplete_keeps_remaining_work(monkeypatch):
    result = {"status": "incomplete", "removed": 2,
              "why": "Removed 2 record files; session files and the receipt remain unfinished."}
    monkeypatch.setattr(lifecycle, "ProjectRecord", lambda project: SimpleNamespace(root=None))
    monkeypatch.setattr(lifecycle, "_delete_one", lambda *args, **kwargs: result)
    monkeypatch.setattr(lifecycle, "receipts", lambda project: ())
    assert lifecycle.delete(PROJECT, scope="project", by="person", now=T0) is result


def test_corrections_delete_cleans_legacy_before_using_held_current_lock(monkeypatch):
    project = record._ProjectId("a" * 64, "b" * 64)
    current = SimpleNamespace(project=project)
    root = SimpleNamespace(exists=lambda: True)
    seen = []
    receipt = {"kept": True}
    monkeypatch.setattr(lifecycle, "ProjectRecord", lambda one: SimpleNamespace(root=root))
    monkeypatch.setattr(lifecycle.shutil, "rmtree", lambda path: seen.append("legacy-folder"))
    # LEAD NOTE (w4c fu5, 2026-12-10): root presence is now an lstat probe through g6.core.fs_probe, which no
    # longer calls the double's exists(); the same True answer for this root moves to that seam (M1).
    real_exists = lifecycle._fs_probe.exists
    monkeypatch.setattr(lifecycle._fs_probe, "exists", lambda path: True if path is root else real_exists(path))

    def old(one, **kwargs):
        assert one == project.legacy
        seen.append("legacy")
        return {"status": "deleted", "removed": 1, "receipt": {"old": True}}

    def held(one, **kwargs):
        assert one is current
        seen.append("current-held")
        return {"status": "deleted", "removed": 2, "receipt": receipt}

    monkeypatch.setattr(lifecycle, "_delete_one", old)
    monkeypatch.setattr(lifecycle, "_delete_locked", held)
    monkeypatch.setattr(lifecycle, "_locked", lambda path: nullcontext())
    write = lifecycle._deletion(current, {"action": "delete", "scope": "project", "by": "person"}, {}, T0)
    assert write() is True
    assert seen == ["legacy", "legacy-folder", "current-held"]
