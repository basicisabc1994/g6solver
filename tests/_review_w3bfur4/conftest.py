"""Keep every test artifact inside this review; avoid pytest's restricted temp ACLs."""
import os
from pathlib import Path
import uuid
import subprocess

import pytest
import g6
from g6.core import host_models
from g6.harness import outcome_history as h


@pytest.fixture
def tmp_path():
    path = Path(os.environ['REVIEW_SCRATCH']) / ('case-' + uuid.uuid4().hex[:12])
    path.mkdir()
    return path


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    assert Path(g6.__file__).resolve().is_relative_to(Path(os.environ['REVIEW_SNAPSHOT']).resolve())
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    monkeypatch.delenv('G6_LEARNING', raising=False)
    monkeypatch.setattr(h, 'learning_reason', lambda **kw: '')
    monkeypatch.setattr(h, 'repository_id', lambda root: 'a' * 64)
    monkeypatch.setattr(host_models, 'find_program', lambda name: None)
    original_run = subprocess.run
    calls = []
    def recorded_run(*args, **kwargs):
        result = original_run(*args, **kwargs)
        calls.append(result.returncode)
        text = (result.stdout or '') + (result.stderr or '') if isinstance(result.stdout, str) else ''
        if text:
            (tmp_path / ('child-' + str(len(calls)) + '.log')).write_text(text, encoding='utf-8')
        return result
    monkeypatch.setattr(subprocess, 'run', recorded_run)
