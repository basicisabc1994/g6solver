import importlib
import json
import os
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]

@pytest.hookimpl(trylast=True)
def pytest_configure(config):
    os.environ['G6_HOME'] = str(ROOT / '.review' / 'home')
    for name, file in json.loads(os.environ.get('REVIEW3_MUTANTS', '{}')).items():
        path = Path(file).resolve()
        assert path.is_relative_to(ROOT / '.review' / 'mut')
        module = importlib.import_module(name)
        exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), module.__dict__)

@pytest.fixture(autouse=True)
def review3_environment(monkeypatch, no_real_host_program):
    monkeypatch.setenv('G6_HOME', str(ROOT / '.review' / 'home'))
    monkeypatch.setenv('G6_CLAUDE', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_CODEX', r'C:\nonexistent\g6-no-host.exe')
    monkeypatch.setenv('G6_DISABLE_LLM', '1')

def pytest_runtest_logreport(report):
    path = os.environ.get('REVIEW3_RESULTS')
    if path:
        with open(path, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(node=report.nodeid, when=report.when, outcome=report.outcome,
                                        error=str(report.longrepr) if report.failed else '')) + '\n')
