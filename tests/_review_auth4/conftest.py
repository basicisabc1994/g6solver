from pathlib import Path
import importlib
import json
import os

import pytest


def pytest_configure(config):
    manifest = os.environ.get('G6_AUTH4_MUTATION')
    if not manifest:
        return
    root = Path(__file__).resolve().parents[2]
    path = Path(manifest).resolve()
    assert path.is_relative_to(root / '.review' / 'mut')
    for name, source in json.loads(path.read_text(encoding='utf-8')).items():
        copied = Path(source).resolve()
        assert copied.is_relative_to(root / '.review' / 'mut')
        module = importlib.import_module(name)
        # Only execute source copies. Keep the module's original data-file location.
        exec(compile(copied.read_text(encoding='utf-8'), str(copied), 'exec'), module.__dict__)


@pytest.fixture(autouse=True)
def review_environment(monkeypatch, no_real_host_program):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.setenv('G6_HOME', str(root / '.review' / 'home'))
    monkeypatch.setenv('G6_CLAUDE', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_CODEX', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')
