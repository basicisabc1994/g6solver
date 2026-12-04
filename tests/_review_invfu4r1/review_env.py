"""Keep the requested offline review environment after repository fixtures."""
import os
import importlib.util
import sys
from pathlib import Path
import pytest


def pin():
    os.environ['G6_HOME'] = os.environ['INV_REVIEW_HOME']
    os.environ['G6_CLAUDE'] = r'C:\nonexistent\g6-no-host.exe'
    os.environ['G6_CODEX'] = r'C:\nonexistent\g6-no-host.exe'
    os.environ['G6_DISABLE_LLM'] = '1'


def pytest_configure(config):
    pin()
    path = os.environ.get('INV_REVIEW_MUTANT')
    if path:
        import g6.harness
        spec = importlib.util.spec_from_file_location('g6.harness.investigator', path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        module.PLAN = Path.cwd() / 'src/g6/harness/data/investigator.txt'
        g6.harness.investigator = module


@pytest.fixture(autouse=True)
def review_environment(request):
    if Path.cwd() / 'tests' in request.path.parents:
        request.getfixturevalue('no_real_host_program')
    pin()
