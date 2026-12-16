"""Avoid pytest's mode-0700 temp directory ACL failure in this Windows sandbox."""
import os
from pathlib import Path
import uuid
import sys
import types
import pytest

# The archived tests are namespace packages. An unrelated installed `tests`
# package must not win over the revision's tests during relative helper imports.
tests = types.ModuleType('tests')
tests.__path__ = [str(Path(os.environ['REVIEW_SNAPSHOT']) / 'tests')]
sys.modules['tests'] = tests


@pytest.fixture(scope='session')
def tmp_path_factory():
    class Factory:
        def __init__(self):
            self.root = Path(os.environ['REVIEW_SCRATCH']) / ('cases-' + uuid.uuid4().hex[:8])
            self.root.mkdir()
        def getbasetemp(self):
            return self.root
        def mktemp(self, basename, numbered=True):
            path = self.root / (basename[:35] + '-' + uuid.uuid4().hex[:8])
            path.mkdir()
            return path
    return Factory()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name)
