"""Candidate: accepted deletion removes the chain then reports nothing erased.

Use a real chain, read, consent and forget; fail only the notice unlink. No git
or model runs, and both stores are inside pytest's review-local temp folder.
"""
import asyncio
from pathlib import Path
from types import SimpleNamespace

from g6.core.ledger import ChainLedger, digest
from g6.harness import outcome_history as history
from g6.mcp import learning_history as surface


def exercise(monkeypatch, tmp_path, *, notice_failure):
    path = tmp_path / "outcomes.jsonl"
    marker = path.with_suffix(".notice")
    row = {"synthetic_rejected_row": 0}
    ChainLedger(path).append(history.KIND, digest(row), row)
    marker.write_text("already disclosed\n", encoding="utf-8")
    monkeypatch.setattr(surface.repo_tests, "checked_repo", lambda root: tmp_path)
    monkeypatch.setattr(history, "repository_id", lambda root: "a" * 64)
    monkeypatch.setattr(history, "store_path", lambda repository: path)
    original_unlink = Path.unlink

    def unlink(target, *args, **kwargs):
        if target == marker and notice_failure:
            raise PermissionError("synthetic notice unlink denied")
        return original_unlink(target, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    dialogs = []

    class Session:
        async def elicit_form(self, **kw):
            dialogs.append(kw["message"])
            return SimpleNamespace(action="accept", content={"value": "Fixture"})

    result = asyncio.run(surface.g6_learning_history(str(tmp_path),
        SimpleNamespace(session=Session(), request_id="partial-erase"), action="forget"))
    assert len(dialogs) == 1 and "1 local check-result" in dialogs[0]
    assert not path.exists()  # establish deletion actually happened before judging the reply
    return result, marker


def test_partial_erase_does_not_claim_nothing_was_erased(monkeypatch, tmp_path):
    result, marker = exercise(monkeypatch, tmp_path, notice_failure=True)
    assert marker.exists()
    assert "Nothing was erased." not in result.get("message", ""), result


def test_control_complete_erase_reports_forgotten(monkeypatch, tmp_path):
    result, marker = exercise(monkeypatch, tmp_path, notice_failure=False)
    assert not marker.exists()
    assert result["status"] == "forgotten" and result["ok"] is True
