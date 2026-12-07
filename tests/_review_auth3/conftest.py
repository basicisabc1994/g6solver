"""Keep this review offline and confined to its own scratch home."""
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def review_environment(monkeypatch, no_real_host_program):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setenv('G6_HOME', str(root / '.review' / 'home'))
    monkeypatch.setenv('G6_CLAUDE', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_CODEX', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
