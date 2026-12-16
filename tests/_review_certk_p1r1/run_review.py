"""Offline, revision-pinned runner. All writes stay in this review directory.

Usage: python tests/_review_certk_p1r1/run_review.py --rev 40ea417a [pytest args]
Use --baseline to select the phase 1 checker/generator/golden tests instead.
"""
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
parser.add_argument('--rev', default='40ea417a')
parser.add_argument('--baseline', action='store_true')
parser.add_argument('--prior-review', action='store_true')
parser.add_argument('--corpus', action='store_true')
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
local_lean = Path.home() / '.elan/toolchains/leanprover--lean4---v4.32.0/bin' / ('lean.exe' if os.name == 'nt' else 'lean')
if local_lean.is_file():
    os.environ.setdefault('G6_LEAN', str(local_lean))
sys.path[:0] = [str(snapshot / 'src'), str(snapshot)]
# Keep an unrelated installed "tests" package from shadowing the archive's namespace package.
tests_package = types.ModuleType('tests')
tests_package.__path__ = [str(snapshot / 'tests')]
sys.modules['tests'] = tests_package
os.chdir(snapshot)
import pytest
from g6.lean.runner import find_lean
try:
    os.environ['CERTK_REVIEW_LEAN'] = find_lean()
except Exception as exc:
    os.environ['CERTK_REVIEW_LEAN'] = str(scratch / 'missing-lean')
    os.environ['CERTK_REVIEW_LEAN_ERROR'] = str(exc)
module_spec = importlib.util.spec_from_file_location('certk_review_plugin', HERE / 'conftest.py')
plugin = importlib.util.module_from_spec(module_spec)
module_spec.loader.exec_module(plugin)
if args.prior_review:
    targets = [str(snapshot / 'tests/_review_certk_p0r4/test_review.py')]
elif args.corpus:
    targets = [str(snapshot / 'tests/skills/test_corpus.py')]
elif args.baseline:
    targets = [str(snapshot / 'tests/completion_certificate' / name) for name in
               ('test_checker.py', 'test_generator.py', 'test_golden.py')]
    # The requested archive intentionally excludes tools/. This test checks tools/certificate_timing.py exists.
    pytest_args = ['-k', 'not format_and_timing_contract', *pytest_args]
else:
    targets = [str(HERE / 'test_review.py'), str(HERE / 'test_shared_parser.py')]
code = pytest.main([*targets, '-q', '-p', 'no:tmpdir', '-p', 'no:cacheprovider', '--noconftest',
                    '--tb=short', *pytest_args], plugins=[plugin])
label = 'prior' if args.prior_review else 'corpus' if args.corpus else 'baseline' if args.baseline else 'review'
(HERE / f'{label}-{rev[:8]}.json').write_text(json.dumps({
    'revision': rev, 'snapshot': str(snapshot), 'exitstatus': int(code), 'reports': plugin.REPORTS,
}, indent=2), encoding='utf-8')
raise SystemExit(code)
