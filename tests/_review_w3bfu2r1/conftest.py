"""Keep artifacts inside REVIEW_SCRATCH; production must come from the run.py snapshot."""
import os
from pathlib import Path
import uuid

import pytest
import g6


@pytest.fixture
def tmp_path():
    path = Path(os.environ['REVIEW_SCRATCH']) / ('case-' + uuid.uuid4().hex[:12])
    path.mkdir()
    return path


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ['REVIEW_SNAPSHOT']).resolve())
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.setenv('G6_CLAUDE', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_CODEX', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
