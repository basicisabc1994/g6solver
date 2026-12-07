"""W5-6 candidate: metadata list re-enters the mutating installation observer."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

from g6.harness import outcome_history as h, session_frame as sf
from g6.mcp import learning_history as surface


def configure(monkeypatch):
    writes = []
    monkeypatch.delenv("G6_LEARNING", raising=False)
    monkeypatch.delenv("G6_PROTECTED_MONITOR", raising=False)
    monkeypatch.setattr(sf.policy, "enabled", lambda: (True, ""))
    frame = object.__new__(sf.Frame)
    manifest = SimpleNamespace(status="complete")
    stored = SimpleNamespace(status="written")
    frame.attachments = ()
    frame._baseline = frame._previous = (manifest, stored)
    frame._state_valid, frame._unsaved, frame._breached = True, False, False
    frame._reusable_observation, frame._last_observation_at = None, None
    def snapshot(moment):
        writes.append(moment)  # actual snapshot persists observations and frame state
        return SimpleNamespace(snapshot=stored)
    frame.snapshot = snapshot
    monkeypatch.setattr(sf.protection, "learning_held", lambda *a, **k: False)
    monkeypatch.setattr(surface.repo_tests, "checked_repo", lambda root: Path("synthetic"))
    monkeypatch.setattr(h, "read", lambda root: h.History("a" * 64))
    monkeypatch.setattr(h, "store_path", lambda repository: Path("outcomes.jsonl"))
    return frame, writes


def test_list_does_not_request_a_persisted_protection_snapshot(monkeypatch):
    frame, writes = configure(monkeypatch)
    with sf.use(frame):
        result = asyncio.run(surface.g6_learning_history("synthetic", None))
    assert result["ok"] is True
    assert writes == [], writes


def test_control_list_without_frame_is_read_only(monkeypatch):
    _, writes = configure(monkeypatch)
    with sf.use(None):
        result = asyncio.run(surface.g6_learning_history("synthetic", None))
    assert result["row_count"] == 0
    assert writes == []
