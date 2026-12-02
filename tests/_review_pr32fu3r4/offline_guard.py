"""Pin review-only state after repository fixtures; load only local mutants."""
import os
from pathlib import Path
import pytest

TREE = Path(__file__).resolve().parents[2]
TMP = os.environ['TMP']


def pin():
    os.environ.update(G6_CLAUDE=r'C:\nonexistent\g6-no-host.exe',
                      G6_CODEX=r'C:\nonexistent\g6-no-host.exe', G6_DISABLE_LLM='1',
                      G6_HOME=str(TREE / '.review/home'), TMP=TMP, TEMP=TMP)


@pytest.hookimpl(trylast=True)
def pytest_configure(config):
    pin()


@pytest.hookimpl(trylast=True)
def pytest_runtest_setup(item):
    pin()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_call(item):
    pin()


@pytest.hookimpl(trylast=True)
def pytest_sessionstart(session):
    mutant = os.environ.get('REVIEW_MUTANT')
    if mutant:
        from g6.harness import investigator as inv
        path = TREE / '.review/mut' / mutant / 'investigator.py'
        exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), inv.__dict__)
