"""Fixtures and machine-readable evidence, with no repository conftest loaded."""
from pathlib import Path
import os
import uuid
import pytest

REPORTS = []

@pytest.fixture(scope='session')
def tmp_path_factory():
    class Factory:
        root = Path(os.environ['CERTK_REVIEW_RUNTIME'])
        def getbasetemp(self):
            return self.root
        def mktemp(self, basename, numbered=True):
            path = self.root / (basename + '-' + uuid.uuid4().hex)
            path.mkdir()
            return path
    return Factory()

@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp('test')

@pytest.fixture(autouse=True)
def local_tempdirs(monkeypatch, tmp_path_factory):
    import tempfile
    class LocalTemporaryDirectory:
        def __init__(self, *args, **kwargs):
            self.path = tmp_path_factory.mktemp('tempdir')
        def __enter__(self):
            return str(self.path)
        def __exit__(self, *args):
            return False
    monkeypatch.setattr(tempfile, 'TemporaryDirectory', LocalTemporaryDirectory)

def pytest_runtest_logreport(report):
    if report.when == 'call' or (report.when == 'setup' and report.outcome != 'passed'):
        REPORTS.append({'node': report.nodeid, 'outcome': report.outcome, 'phase': report.when,
                        'failure': str(report.longrepr) if report.failed or report.skipped else ''})

def pytest_collectreport(report):
    if report.skipped or report.failed:
        REPORTS.append({'node': report.nodeid, 'outcome': report.outcome, 'phase': 'collection',
                        'failure': str(report.longrepr)})
