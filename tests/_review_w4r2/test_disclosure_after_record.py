"""Candidate only: disclosure must account for writes before permission changed.

Receipt admission is stood in here; the store lock, persisted chain, permission
checks and disclosure are real. This tests accounting, not receipt authenticity.
"""
from types import SimpleNamespace

from g6.core.ledger import ChainLedger
from g6.harness import outcome_history as history, session_frame


def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: True))
    monkeypatch.setattr(history, "repository_id", lambda root: "a" * 64)
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / "history.jsonl")
    monkeypatch.setattr(history, "_admitted", lambda row, repository: True)

    def revoke_before_notice(root):
        monkeypatch.setenv("G6_LEARNING", "off")
        return ""

    monkeypatch.setattr(history, "take_notice", revoke_before_notice)


def test_disclosure_does_not_deny_outcomes_already_recorded(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    history._record(tmp_path, {"fixture": "previously executed and admitted stated check"})
    assert len(ChainLedger(history.store_path("a" * 64)).entries()) == 1
    # A stated check was recorded, but there were no retained checks in this review.
    reply = {"assessment": {"completion": {"activities": []}}}
    note = history.disclose(reply, tmp_path)["assessment"]["completion"]["learning"]["note"]
    assert "held" in note.lower()
    assert "no outcomes recorded" not in note, "the disclosure denies the outcome this review already persisted"


def test_control_hold_without_prior_outcomes_can_say_nothing_recorded(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    reply = {"assessment": {"completion": {"activities": []}}}
    note = history.disclose(reply, tmp_path)["assessment"]["completion"]["learning"]["note"]
    assert "G6_LEARNING=off" in note and "no outcomes recorded" in note
    assert not history.store_path("a" * 64).exists()
