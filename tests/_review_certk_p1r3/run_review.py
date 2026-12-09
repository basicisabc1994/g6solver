"""Offline revision-snapshot runner for certk-p1 review 3; every runtime write stays beside this file.

Usage (from the worktree root):
    python -X utf8 -B tests/_review_certk_p1r3/run_review.py --rev 8a43e84a --suite review [pytest args]

Suites: review (this review's tests), golden, checker, repair1, repair2, generator (the snapshot's
tests/completion_certificate files), p1r1, p1r2, p0, p0r2, p0r3, p0r4 (earlier reviews' test files, as archived
in the snapshot). G6_LEAN must name the real Lean 4.32.0 binary (never the elan shim); without it the Lean-backed
tests skip.
"""
from pathlib import Path
import argparse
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
parser.add_argument('--rev', default='8a43e84a')
parser.add_argument('--suite', default='review')
args, pytest_args = parser.parse_known_args()
rev = subprocess.check_output(['git', 'rev-parse', '--verify', args.rev + '^{commit}'], cwd=ROOT, text=True).strip()
snapshot = HERE / 'snapshots' / rev[:8]   # short: deep fixture paths must stay under MAX_PATH
if not (snapshot / 'pyproject.toml').is_file():
    archive = subprocess.check_output(['git', 'archive', rev, 'src', 'tests', 'docs', 'tools/certificate_timing.py', 'pyproject.toml'], cwd=ROOT)
    snapshot.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(snapshot, filter='data')
scratch = HERE / 'runtime' / (args.suite + '-' + rev[:8] + '-' + uuid.uuid4().hex[:12])
(scratch / 'tmp').mkdir(parents=True)
(scratch / 'basetemp').mkdir()
for key in ('TEMP', 'TMP', 'TMPDIR'):
    os.environ[key] = str(scratch / 'tmp')
os.environ['G6_HOME'] = str(scratch / 'g6home')
os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
os.environ['CERTK_REVIEW_SNAPSHOT'] = str(snapshot)
os.environ['CERTK_REVIEW_RUNTIME'] = str(scratch / 'tmp')
os.environ['CERTK_REVIEW_LEAN'] = os.environ.get('G6_LEAN') or str(scratch / 'missing-lean.exe')
sys.path[:0] = [str(snapshot / 'src'), str(snapshot)]
tests_package = types.ModuleType('tests')
tests_package.__path__ = [str(snapshot / 'tests')]
sys.modules['tests'] = tests_package
os.chdir(snapshot)
import pytest  # noqa: E402

REPO = {'golden': 'test_golden.py', 'checker': 'test_checker.py', 'repair1': 'test_checker_repair1.py',
        'repair2': 'test_checker_repair2.py', 'generator': 'test_generator.py'}
PRIOR = {'p1r1': ('test_review.py', 'test_shared_parser.py'), 'p1r2': ('test_review.py',),
         'p0': ('test_review.py',), 'p0r2': ('test_review.py',), 'p0r3': ('test_review.py',),
         'p0r4': ('test_review.py',)}
if args.suite == 'review':
    targets = [str(HERE / 'test_review.py')]
elif args.suite in REPO:
    targets = [str(snapshot / 'tests/completion_certificate' / REPO[args.suite])]
elif args.suite in PRIOR:
    targets = [str(snapshot / 'tests' / f'_review_certk_{args.suite}' / n) for n in PRIOR[args.suite]]
else:
    raise SystemExit(f'unknown suite {args.suite}')
REPORTS = []


def _clean(text):
    for path, label in ((snapshot, '<snapshot>'), (ROOT, '<worktree>'), (Path.home(), '<home>')):
        for form in (str(path).replace('\\', '\\\\'), str(path), str(path).replace('\\', '/')):
            text = text.replace(form, label)
    return text


class Collect:
    @staticmethod
    def pytest_runtest_logreport(report):
        if report.when == 'call' or report.outcome != 'passed':
            REPORTS.append({'node': _clean(report.nodeid), 'outcome': report.outcome, 'phase': report.when,
                            'failure': _clean(str(report.longrepr))[-1500:] if report.failed or report.skipped
                            else ''})


code = pytest.main([*targets, '-q', '-p', 'no:cacheprovider', '--noconftest', '--basetemp',
                    str(scratch / 'basetemp'), '--tb=short', '--rootdir', str(snapshot), *pytest_args],
                   plugins=[Collect()])
(HERE / 'results').mkdir(exist_ok=True)
(HERE / 'results' / f'{args.suite}-{rev[:8]}.json').write_text(json.dumps({
    'revision': rev, 'suite': args.suite, 'exitstatus': int(code), 'reports': REPORTS,
}, indent=2), encoding='utf-8')
raise SystemExit(code)
