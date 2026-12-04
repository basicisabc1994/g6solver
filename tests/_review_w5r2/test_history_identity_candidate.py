"""Candidate C3: the dialog's count/store must belong to the fingerprinted repo.

Use real ledgers, real read/list, real consent and real forget. Only the root
identity read is scripted to model unrelated histories becoming HEAD in turn.
No git command or model runs. Rejected rows still belong in the dialog's count.
"""
import asyncio
from pathlib import Path
from types import SimpleNamespace

from g6.core.ledger import ChainLedger, digest
from g6.harness import outcome_history as history
from g6.mcp import learning_history as surface

A, B = "a" * 64, "b" * 64


def exercise(monkeypatch, tmp_path, *, race):
    stores = {identity: tmp_path / (identity + ".jsonl") for identity in (A, B)}
    for identity, count in ((A, 2), (B, 1)):
        ledger = ChainLedger(stores[identity])
        for index in range(count):
            row = {"synthetic_rejected_row": index}
            ledger.append(history.KIND, digest(row), row)
    before = {identity: path.read_bytes() for identity, path in stores.items()}
    monkeypatch.setattr(surface.repo_tests, "checked_repo", lambda root: tmp_path)
    monkeypatch.setattr(history, "store_path", lambda identity: stores[identity])
    identities = iter((A, B if race else A, A))
    monkeypatch.setattr(history, "repository_id", lambda root: next(identities))
    dialogs = []

    class Session:
        async def elicit_form(self, **kw):
            dialogs.append(kw["message"])
            return SimpleNamespace(action="accept", content={"value": "Fixture"})

    with surface.cloud.collect_sources():
        result = asyncio.run(surface.g6_learning_history(str(tmp_path),
            SimpleNamespace(session=Session(), request_id="history-identity"), action="forget"))
    return result, stores, before, dialogs


def test_identity_changed_before_count_cannot_erase_another_store(monkeypatch, tmp_path):
    result, stores, before, dialogs = exercise(monkeypatch, tmp_path, race=True)
    # If a dialog was shown, it names B's one row. It never described A's two.
    assert not dialogs or str(stores[B]) in dialogs[0]
    assert stores[A].exists() and stores[A].read_bytes() == before[A], result
    assert stores[B].read_bytes() == before[B]
    assert result["status"] == "refused"


def test_control_stable_identity_erases_only_the_described_store(monkeypatch, tmp_path):
    result, stores, before, dialogs = exercise(monkeypatch, tmp_path, race=False)
    assert len(dialogs) == 1 and str(stores[A]) in dialogs[0]
    assert "2 local check-result" in dialogs[0]
    assert result["status"] == "forgotten" and not stores[A].exists()
    assert stores[B].read_bytes() == before[B]
