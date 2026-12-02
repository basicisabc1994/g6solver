"""Review 3 isolation and source-copy mutation loader. Never starts a host/model."""
import importlib
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def pytest_configure(config):
    os.environ['G6_HOME'] = str(ROOT / '.review' / 'home')
    path = os.environ.get('G6_R3_MUTANT')
    if path:
        module = importlib.import_module(os.environ['G6_R3_MODULE'])
        module.__file__ = path
        exec(compile(Path(path).read_text(encoding='utf-8'), path, 'exec'), module.__dict__)


@pytest.fixture(autouse=True)
def review3_environment(monkeypatch, no_real_host_program):
    monkeypatch.setenv('G6_HOME', str(ROOT / '.review' / 'home'))
    monkeypatch.setenv('G6_CLAUDE', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_CODEX', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')


def pytest_runtest_logreport(report):
    if report.failed:
        print('\nREVIEW3 FAILURE', report.nodeid, '\n', str(report.longrepr)[-3000:])
