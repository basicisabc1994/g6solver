"""Real ledger/consent/erase checks that do not depend on OS code confinement."""
import asyncio
import json
from types import SimpleNamespace

import pytest

from g6.core.ledger import ChainLedger, digest
from g6.harness import outcome_history as history
from g6.mcp import learning_history as surface


@pytest.mark.parametrize("action", ["accept", "decline", "cancel", "unavailable", "no_name", "changed"])
def test_only_accepted_unchanged_snapshot_is_erased(monkeypatch, tmp_path, action):
    identity = "a" * 64
    path = tmp_path / "outcomes.jsonl"
    row = {"synthetic_rejected_row": 0, "check_source": "SECRET_CHECK_BYTES"}
    ChainLedger(path).append(history.KIND, digest(row), row)
    monkeypatch.setattr(surface.repo_tests, "checked_repo", lambda root: tmp_path)
    monkeypatch.setattr(history, "repository_id", lambda root: identity)
    monkeypatch.setattr(history, "store_path", lambda repository: path)
    before = path.read_bytes()
    before_listing = asyncio.run(surface.g6_learning_history(str(tmp_path), None))
    assert before_listing["row_count"] == 1 and before_listing["rejected_count"] == 1
    assert "SECRET_CHECK_BYTES" not in json.dumps(before_listing)
    assert path.read_bytes() == before
    shown = []

    class Session:
        async def elicit_form(self, **kw):
            shown.append(kw["message"])
            assert "1 local check-result" in kw["message"]
            if action == "unavailable":
                raise NotImplementedError
            if action == "changed":
                added = {"appended_during_dialog": 1}
                ChainLedger(path).append(history.KIND, digest(added), added)
            return SimpleNamespace(action="accept" if action in ("changed", "no_name") else action,
                                   content={"value": "" if action == "no_name" else "Fixture"})

    result = asyncio.run(surface.g6_learning_history(str(tmp_path),
        SimpleNamespace(session=Session(), request_id="history-guard"), action="forget"))
    assert len(shown) == 1
    if action == "accept":
        assert result["status"] == "forgotten" and not path.exists()
    else:
        assert result["status"] == "refused" and path.exists()
        if action == "changed":
            assert len(ChainLedger(path).entries()) == 2
        else:
            assert path.read_bytes() == before


def test_client_with_no_elicitation_session_erases_nothing(monkeypatch, tmp_path):
    path = tmp_path / "outcomes.jsonl"
    row = {"synthetic_rejected_row": 0}
    ChainLedger(path).append(history.KIND, digest(row), row)
    monkeypatch.setattr(surface.repo_tests, "checked_repo", lambda root: tmp_path)
    monkeypatch.setattr(history, "repository_id", lambda root: "a" * 64)
    monkeypatch.setattr(history, "store_path", lambda repository: path)
    before = path.read_bytes()
    result = asyncio.run(surface.g6_learning_history(str(tmp_path), None, action="forget"))
    assert result["status"] == "refused" and path.read_bytes() == before
    assert "Nothing was erased" in str(result)
