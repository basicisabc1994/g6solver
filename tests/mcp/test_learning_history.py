"""Local history metadata, with deletion authorized only by the client's dialog."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.invariants import check_envelope


@pytest.mark.parametrize("action", ["accept", "decline", "cancel", "unavailable", "changed"])
def test_history_dialog_fingerprints_before_asking(monkeypatch, action):
    from g6.harness import outcome_history as h
    from g6.mcp import learning_history as surface
    from g6.workforce import repo_tests
    order, erased = [], []
    monkeypatch.setattr(repo_tests, "checked_repo", lambda root: Path("repo"))
    monkeypatch.setattr(h, "read", lambda root: h.History("a" * 64, ({"classification": "not_refuted"},)))
    monkeypatch.setattr(h, "store_path", lambda repository: Path("outcomes.jsonl"))
    monkeypatch.setattr(h, "fingerprint", lambda repository: order.append("fingerprint") or "before")
    monkeypatch.setattr(h, "repository_id", lambda root: "a" * 64)
    from contextlib import nullcontext
    monkeypatch.setattr(h.receipt_store, "_locked", lambda path: nullcontext())
    def forget(root, repository, *, expected):
        order.append("erase")
        assert expected == "before"
        if action == "changed":
            raise ValueError("history changed while the dialog was open; nothing removed")
        erased.append(repository)
    monkeypatch.setattr(h, "forget", forget)
    class Session:
        async def elicit_form(self, **kw):
            order.append("dialog")
            assert "1" in kw["message"]
            if action == "unavailable":
                raise NotImplementedError
            return SimpleNamespace(action="accept" if action == "changed" else action, content={"value": "Fixture"})
    result = asyncio.run(surface.g6_learning_history("repo", SimpleNamespace(session=Session(), request_id="id"),
                                                   action="forget"))
    assert order[:2] == ["fingerprint", "dialog"]
    assert bool(erased) is (action == "accept")
    assert result["ok"] is (action == "accept")
    assert check_envelope(result) == []
    assert result["completion_state"] == ("qualified-draft" if action == "accept" else "blocked-escalated")
    if action in ("decline", "cancel", "unavailable"):
        from g6.metaharness import schema
        assert result["warning_card"]["code"] == {
            "decline": schema.CONSENT_DECLINED, "cancel": schema.CONSENT_CANCELLED,
            "unavailable": schema.CONSENT_NO_DIALOG}[action]


def test_list_has_no_check_text_or_dialog(monkeypatch):
    from g6.harness import outcome_history as h
    from g6.mcp import learning_history as surface
    from g6.workforce import repo_tests
    monkeypatch.setattr(repo_tests, "checked_repo", lambda root: Path("repo"))
    row = {"classification": "counterexample", "check": {"source": "secret", "sha256": "a", "file": "test_a"}}
    monkeypatch.setattr(h, "read", lambda root: h.History("a" * 64, (row,)))
    monkeypatch.setattr(h, "store_path", lambda repository: Path("outcomes.jsonl"))
    monkeypatch.setattr(h, "learning_reason", lambda **kw: "Learning held: fixture")
    from g6.core import cloud_consent as cloud
    with cloud.collect_sources():
        result = asyncio.run(surface.g6_learning_history("repo", None))
        assert cloud.output_sources(result) is not None
        assert cloud.UNKNOWN not in cloud.output_sources(result)
    assert result["row_count"] == result["retained_count"] == 1
    assert check_envelope(result) == []
    assert result["learning_held"] is True and result["off_switch"] == "G6_LEARNING=off"
    assert "secret" not in str(result)


def test_unreadable_chain_has_unknown_count_and_cannot_be_forgotten(monkeypatch):
    from contextlib import nullcontext
    from g6.harness import outcome_history as h
    from g6.mcp import learning_history as surface
    from g6.workforce import repo_tests
    monkeypatch.setattr(repo_tests, "checked_repo", lambda root: Path("repo"))
    monkeypatch.setattr(h, "repository_id", lambda root: "a" * 64)
    monkeypatch.setattr(h, "read", lambda root: h.History("a" * 64, rejected=1, unavailable="unreadable"))
    monkeypatch.setattr(h, "store_path", lambda repository: Path("outcomes.jsonl"))
    monkeypatch.setattr(h, "fingerprint", lambda repository: "before")
    monkeypatch.setattr(h.receipt_store, "_locked", lambda path: nullcontext())
    listed = asyncio.run(surface.g6_learning_history("repo", None))
    assert listed["row_count"] is None
    refused = asyncio.run(surface.g6_learning_history("repo", None, action="forget"))
    assert refused["ok"] is False and refused["status"] == "refused"
    assert check_envelope(refused) == []
