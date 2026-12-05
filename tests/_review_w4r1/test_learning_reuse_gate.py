"""Sandbox-limited candidates: learning must still be allowed when reuse is admitted."""
import hashlib
from types import SimpleNamespace

from g6.harness import outcome_history as history, session_frame


SOURCE = "def test_keep():\n    assert True\n"


def setup_history(monkeypatch, root, *, revoke):
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: True))
    row = {"check": {"file": "test_keep.py", "source": SOURCE,
                     "sha256": hashlib.sha256(SOURCE.encode()).hexdigest(), "test": "test_keep"},
           "node": "test_keep.py::test_keep", "modules": [], "finding": "prior reproduction"}

    def read(root):
        # A deterministic interleaving: permission is withdrawn while history is being read.
        if revoke:
            monkeypatch.setenv("G6_LEARNING", "off")
        return SimpleNamespace(retained=(row,))

    monkeypatch.setattr(history, "read", read)
    return SimpleNamespace(repo=root, files=[])


def test_reuse_is_held_if_learning_is_revoked_during_history_read(tmp_path, monkeypatch):
    change = setup_history(monkeypatch, tmp_path, revoke=True)
    checks, origins, _ = history.retained_checks(change, "R")
    assert "held" in history.learning_reason()
    assert checks == [] and origins == {}, "retained checks escaped after G6_LEARNING became off"


def test_control_reuse_is_available_while_learning_stays_allowed(tmp_path, monkeypatch):
    change = setup_history(monkeypatch, tmp_path, revoke=False)
    checks, origins, _ = history.retained_checks(change, "R")
    assert len(checks) == len(origins) == 1
    assert history.learning_reason() == ""
