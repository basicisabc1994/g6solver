"""Offline revision-snapshot runner; all runtime writes stay beside this file."""
from pathlib import Path
import argparse
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
import types
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.dont_write_bytecode = True
parser = argparse.ArgumentParser()
parser.add_argument('--rev', default='8641787d')
parser.add_argument('--suite', choices=('review', 'baseline', 'repair1', 'review1'), default='review')
args, pytest_args = parser.parse_known_args()
rev = subprocess.check_output(['git', 'rev-parse', '--verify', args.rev + '^{commit}'], cwd=ROOT, text=True).strip()
snapshot = HERE / 'snapshots' / rev
if not (snapshot / 'pyproject.toml').is_file():
    archive = subprocess.check_output(['git', 'archive', rev, 'src', 'tests', 'docs', 'pyproject.toml'], cwd=ROOT)
    snapshot.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(snapshot, filter='data')
scratch = HERE / 'runtime' / (rev[:8] + '-' + uuid.uuid4().hex)
scratch.mkdir(parents=True)
for key in ('TEMP', 'TMP', 'TMPDIR', 'G6_HOME'):
    os.environ[key] = str(scratch)
for key in ('G6_CLAUDE', 'G6_CODEX'):
    os.environ[key] = str(scratch / 'missing-host')
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
os.environ['CERTK_REVIEW_SNAPSHOT'] = str(snapshot)
os.environ['CERTK_REVIEW_RUNTIME'] = str(scratch)
local_lean = Path.home() / '.elan/toolchains/leanprover--lean4---v4.32.0/bin/lean.exe'
if local_lean.is_file():
    os.environ.setdefault('G6_LEAN', str(local_lean))
# Never execute the elan shim (which can attempt a network install).
os.environ['CERTK_REVIEW_LEAN'] = os.environ.get('G6_LEAN', str(scratch / 'missing-lean.exe'))
sys.path[:0] = [str(snapshot / 'src'), str(snapshot)]
tests_package = types.ModuleType('tests')
tests_package.__path__ = [str(snapshot / 'tests')]
sys.modules['tests'] = tests_package
os.chdir(snapshot)
import pytest
module_spec = importlib.util.spec_from_file_location('certk_review2_plugin', HERE / 'conftest.py')
plugin = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(plugin)
if args.suite == 'review':
    targets = [str(HERE / 'test_review.py')]
elif args.suite == 'baseline':
    targets = [str(snapshot / 'tests/completion_certificate' / name) for name in
               ('test_checker.py', 'test_generator.py', 'test_golden.py')]
    pytest_args = ['-k', 'not format_and_timing_contract', *pytest_args]
elif args.suite == 'repair1':
    targets = [str(snapshot / 'tests/completion_certificate/test_checker_repair1.py')]
else:
    targets = [str(snapshot / 'tests/_review_certk_p1r1' / name) for name in
               ('test_review.py', 'test_shared_parser.py')]
code = pytest.main([*targets, '-q', '-p', 'no:tmpdir', '-p', 'no:cacheprovider', '--noconftest',
                    '--tb=short', *pytest_args], plugins=[plugin])
(HERE / f'{args.suite}-{rev[:8]}.json').write_text(json.dumps({
    'revision': rev, 'snapshot': str(snapshot), 'exitstatus': int(code), 'reports': plugin.REPORTS,
}, indent=2), encoding='utf-8')
raise SystemExit(code)
