"""Unexecuted CAP and admission-lock guards using already-admitted history rows."""
import hashlib
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from g6.harness import outcome_history as history, session_frame
from g6.workforce import receipt_store


def retained_rows():
    rows = []
    for index in range(6):
        source = f"def test_kept():\n    assert True  # admitted example {index}\n"
        rows.append({"classification": "counterexample", "node": f"test_kept_{index}.py::test_kept",
            "modules": [], "finding": "prior reproduction", "check": {
                "source": source, "file": f"test_kept_{index}.py", "test": "test_kept",
                "sha256": hashlib.sha256(source.encode()).hexdigest()}})
    return tuple(rows)


def test_retained_admission_never_releases_more_than_five(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "learning_reason", lambda: "")
    monkeypatch.setattr(history, "read", lambda root: history.History("a" * 64, retained_rows()))
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / "outcomes")
    checks, origins, skipped = history.retained_checks(SimpleNamespace(repo=tmp_path, files=[]), "R")
    assert len(checks) == len(origins) == 5
    assert len(skipped) == 1 and "limit of 5" in skipped[0]["reason"]


@pytest.mark.parametrize("swap", [False, True])
def test_admission_rechecks_the_active_frame_under_the_history_owned_lock(tmp_path, monkeypatch, swap):
    good = SimpleNamespace(learning_allowed=lambda: True)
    held = SimpleNamespace(learning_allowed=lambda: False)
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(history, "read", lambda root: history.History("a" * 64, retained_rows()[:1]))
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / repository)
    monkeypatch.setattr(history, "repository_id", lambda root: pytest.fail("repository identity was re-resolved"))
    locks = []

    @contextmanager
    def locked(path):
        locks.append(path.name)
        with session_frame.use(held if swap else good):
            yield

    monkeypatch.setattr(receipt_store, "_locked", locked)
    with session_frame.use(good):
        checks, origins, skipped = history.retained_checks(SimpleNamespace(repo=tmp_path, files=[]), "R")
    assert locks == ["a" * 64]
    if swap:
        assert checks == [] and origins == {} and skipped == []
    else:
        assert len(checks) == len(origins) == 1 and skipped == []
