"""Learning switches and receipt-owned persistence on the Stop opt-in."""
from types import SimpleNamespace

from g6.harness import outcome_history as history, session_frame


def test_learning_off_stops_before_store_reads_and_writes(monkeypatch):
    monkeypatch.setenv("G6_LEARNING", "off")
    monkeypatch.setattr(history, "repository_id", lambda root: (_ for _ in ()).throw(AssertionError("store accessed")))
    assert "G6_LEARNING=off" in history.learning_reason()
    assert history.retained_checks(SimpleNamespace(repo=None), "R") == ([], {}, [])
    history._record(None, {})


def test_protected_learning_hold_and_missing_frame_are_fail_closed(monkeypatch):
    monkeypatch.delenv("G6_LEARNING", raising=False)
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: False))
    assert "held" in history.learning_reason()
    monkeypatch.setattr(session_frame, "current", lambda: None)
    assert "held" in history.learning_reason()


def test_notice_names_a_real_off_switch():
    assert "G6_LEARNING=off" in history.NOTICE
    # Wave 4 had no such tool; W5-6 now supplies the real inspect/forget route.
    assert "g6_learning_history" in history.NOTICE
