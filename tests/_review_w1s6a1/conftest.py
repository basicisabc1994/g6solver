"""Review-only isolation; all mutable fixtures live under .review/mut."""
from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def review_environment(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setenv("G6_HOME", str(root / ".review" / "home"))
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
