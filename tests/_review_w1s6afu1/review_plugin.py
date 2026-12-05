"""Review isolation; no host/model calls, mutation copies only."""
import importlib
import os
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]

@pytest.hookimpl(trylast=True)
def pytest_configure(config):
    os.environ['G6_HOME'] = str(ROOT / '.review' / 'home')
    path = os.environ.get('G6_FU1_MUTANT')
    if path:
        module = importlib.import_module('g6.harness.model_free_probes')
        exec(compile(Path(path).read_text(encoding='utf-8'), path, 'exec'), module.__dict__)

@pytest.fixture(autouse=True)
def fu1_environment(monkeypatch, no_real_host_program):
    monkeypatch.setenv('G6_HOME', str(ROOT / '.review' / 'home'))
    for key in ('G6_CLAUDE', 'G6_CODEX'):
        monkeypatch.setenv(key, r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')


def pytest_runtest_logreport(report):
    path = os.environ.get('G6_FU1_REPORTS')
    if path:
        import json
        with Path(path).open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(node=report.nodeid, when=report.when, outcome=report.outcome,
                         error=str(report.longrepr) if report.failed else ''), ensure_ascii=True) + '\n')
