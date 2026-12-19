"""Offline revision-snapshot runner for certk-p1-fu4 review 3; every runtime write stays beside this file.

Usage (from the worktree root, G6_LEAN naming the real Lean 4.32.0 lean.exe, not the elan shim):
    python -X utf8 -B tests/_review_certk_fu4r3/run_review.py --rev fcb8b465 --suite review [pytest args]

Suites: review (this folder's test_review.py, always this copy, against the named revision's snapshot);
golden, checker, repair1..3, fu_repair1..3c, fu2_repair1..3c3, end_to_end, generator, outside_confined (the snapshot's
tests/completion_certificate files); lean_check_proof, lean_search, lean_block, lean_fu3_repair1..3
(tests/lean); core_refusals (tests/core/test_refusals.py); p0, p0r2..p0r4, p1r1..p1r4, fu1, fu2, fu2r1..fu2r4, fu3r1, fu3r2, fu3r3, fu4r1, fu4r2
(earlier reviews' test files as archived in the snapshot; a review folder's own conftest.py is loaded as a plugin).
Each test file runs in its own Python process (300 s outer limit, pytest-timeout 240 s per test) with fresh
CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP folders under runs/, G6_CLAUDE and G6_CODEX naming a missing
program and G6_DISABLE_LLM=1. Production code is loaded from snapshots/<rev8>/, a `git archive` of src, tests, docs,
tools/certificate_timing.py (when present) and pyproject.toml. Results go to results/<suite>-<rev8>.json with local
paths masked. If G6_LEAN is unset, the pinned toolchain under the user's elan home is used (read from the environment,
never stored). --clean removes this revision's snapshot after the run.
"""
from pathlib import Path
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--rev', default='fcb8b465')
parser.add_argument('--suite', default='review')
parser.add_argument('--keep-runs', action='store_true')
parser.add_argument('--clean', action='store_true')
args, pytest_args = parser.parse_known_args()
rev = subprocess.check_output(['git', 'rev-parse', '--verify', args.rev + '^{commit}'], cwd=ROOT, text=True).strip()
snapshot = HERE / 'snapshots' / rev[:8]   # short: deep fixture paths must stay under MAX_PATH
if not (snapshot / 'pyproject.toml').is_file():
    names = ['src', 'tests', 'docs', 'pyproject.toml']
    if subprocess.run(['git', 'cat-file', '-e', f'{rev}:tools/certificate_timing.py'], cwd=ROOT).returncode == 0:
        names.append('tools/certificate_timing.py')
    archive = subprocess.check_output(['git', 'archive', rev, *names], cwd=ROOT)
    snapshot.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(snapshot, filter='data')

REPO = {'golden': 'test_golden.py', 'checker': 'test_checker.py', 'repair1': 'test_checker_repair1.py',
        'repair2': 'test_checker_repair2.py', 'repair3': 'test_checker_repair3.py', 'generator': 'test_generator.py',
        'fu_repair1': 'test_checker_fu_repair1.py', 'fu_repair2': 'test_checker_fu_repair2.py',
        'fu_repair3': 'test_checker_fu_repair3.py', 'fu_repair3c': 'test_checker_fu_repair3c.py',
        'end_to_end': 'test_end_to_end_example.py', 'fu2_repair1': 'test_checker_fu2_repair1.py',
        'fu2_repair2': 'test_checker_fu2_repair2.py', 'fu2_repair3': 'test_checker_fu2_repair3.py',
        'fu2_repair3c': 'test_checker_fu2_repair3c.py', 'fu2_repair3c2': 'test_checker_fu2_repair3c2.py',
        'fu2_repair3c3': 'test_checker_fu2_repair3c3.py', 'outside_confined': '../core/test_outside_programs_confined.py',
        'core_refusals': '../core/test_refusals.py'}
LEAN = {'lean_check_proof': 'test_check_proof.py', 'lean_search': 'test_search.py', 'lean_block': 'test_lean_block.py',
        'lean_fu3_repair1': 'test_certk_fu3_repair1.py', 'lean_fu3_repair2': 'test_certk_fu3_repair2.py',
        'lean_fu3_repair3': 'test_certk_fu3_repair3.py'}
PRIOR = {'p1r1': ('test_review.py', 'test_shared_parser.py'), 'p1r2': ('test_review.py',), 'p1r3': ('test_review.py',),
         'p1r4': ('test_review.py',), 'p0': ('test_review.py',), 'p0r2': ('test_review.py',),
         'p0r3': ('test_review.py',), 'p0r4': ('test_review.py',), 'fu1': ('test_review.py',), 'fu2': ('test_review.py',),
         'fu2r1': ('test_review.py',), 'fu2r2': ('test_review.py',), 'fu2r3': ('test_review.py',),
         'fu2r4': ('test_review.py',), 'fu3r1': ('test_review.py',), 'fu3r2': ('test_review.py',), 'fu3r3': ('test_review.py',), 'fu4r1': ('test_review.py',), 'fu4r2': ('test_review.py',)}
if args.suite == 'review':
    targets, plugin = [HERE / 'test_review.py'], None
elif args.suite in LEAN:
    targets, plugin = [snapshot / 'tests' / 'lean' / LEAN[args.suite]], None
elif args.suite in REPO:
    targets, plugin = [snapshot / 'tests' / 'completion_certificate' / REPO[args.suite]], None
elif args.suite in PRIOR:
    folder = snapshot / 'tests' / f'_review_certk_{args.suite}'
    targets = [folder / name for name in PRIOR[args.suite]]
    plugin = folder / 'conftest.py' if (folder / 'conftest.py').is_file() else None
else:
    raise SystemExit(f'unknown suite {args.suite}')
missing = [str(t) for t in targets if not t.is_file()]
if missing:
    raise SystemExit(f'suite {args.suite} has no file at {rev[:8]}')

# The child: a namespace shim so an unrelated installed "tests" package cannot shadow the archive, the prior
# review's own conftest as a plugin (repository conftests are never loaded), and a per-test evidence collector.
CHILD = r'''
import importlib.util, json, os, sys, types
snapshot, target, plugin_path, basetemp, out = sys.argv[1:6]
extra = json.loads(sys.argv[6])
tests_package = types.ModuleType('tests')
tests_package.__path__ = [os.path.join(snapshot, 'tests')]
sys.modules['tests'] = tests_package
os.chdir(snapshot)
import pytest
reports = []
class Collect:
    @staticmethod
    def pytest_runtest_logreport(report):
        if report.when == 'call' or report.outcome != 'passed':
            reports.append({'node': report.nodeid, 'outcome': report.outcome, 'phase': report.when,
                            'xfail': hasattr(report, 'wasxfail'),
                            'failure': str(report.longrepr)[-2500:] if report.failed or report.skipped else ''})
    @staticmethod
    def pytest_collectreport(report):
        if report.failed:
            reports.append({'node': report.nodeid, 'outcome': 'failed', 'phase': 'collection',
                            'failure': str(report.longrepr)[-2500:]})
plugins = [Collect()]
options = []
if plugin_path:
    spec = importlib.util.spec_from_file_location('certk_prior_review_plugin', plugin_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    plugins.append(module)
    options = ['-p', 'no:tmpdir']
code = pytest.main([target, '-q', '-p', 'no:cacheprovider', '-p', 'pytest_timeout', '--timeout', '240', *options,
                    '--noconftest', '--basetemp', basetemp, '--tb=short', '--rootdir', snapshot, *extra],
                   plugins=plugins)
with open(out, 'w', encoding='utf-8') as handle:
    json.dump({'exitstatus': int(code), 'reports': reports}, handle)
'''


def _clean(text):
    for path, label in ((snapshot, '<snapshot>'), (ROOT, '<worktree>'), (Path.home(), '<home>')):
        for form in (str(path).replace('\\', '\\\\'), str(path), str(path).replace('\\', '/')):
            text = text.replace(form, label)
    return text


lean = os.environ.get('G6_LEAN', '')
if not lean:
    candidate = Path.home() / '.elan' / 'toolchains' / 'leanprover--lean4---v4.32.0' / 'bin' / 'lean.exe'
    lean = str(candidate) if candidate.is_file() else ''
results, worst = [], 0
for target in targets:
    run = HERE / 'runs' / f'{args.suite}-{rev[:8]}-{uuid.uuid4().hex[:8]}'
    for name in ('cfg', 'codex', 'g6home', 'tmp', 'bt', 'rt'):
        (run / name).mkdir(parents=True, exist_ok=True)
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP')}
    no_host = 'C' + r':\nonexistent\g6-no-host.exe'   # a program that does not exist: no host model can start
    env.update({
        'PYTHONPATH': f'{snapshot / "src"}{os.pathsep}{snapshot}', 'PYTHONDONTWRITEBYTECODE': '1',
        'PYTEST_DISABLE_PLUGIN_AUTOLOAD': '1', 'G6_CLAUDE': no_host, 'G6_CODEX': no_host, 'G6_DISABLE_LLM': '1',
        'CLAUDE_CONFIG_DIR': str(run / 'cfg'), 'CODEX_HOME': str(run / 'codex'), 'G6_HOME': str(run / 'g6home'),
        'TMP': str(run / 'tmp'), 'TEMP': str(run / 'tmp'), 'TMPDIR': str(run / 'tmp'),
        'CERTK_REVIEW_SNAPSHOT': str(snapshot), 'CERTK_REVIEW_RUNTIME': str(run / 'rt'),
        'CERTK_REVIEW_LEAN': lean or str(run / 'missing-lean.exe'), 'G6_LEAN': lean or str(run / 'missing-lean.exe'),
    })
    out = run / 'result.json'
    command = [sys.executable, '-X', 'utf8', '-B', '-c', CHILD, str(snapshot), str(target),
               str(plugin) if plugin else '', str(run / 'bt'), str(out), json.dumps(pytest_args)]
    try:
        proc = subprocess.run(command, env=env, cwd=snapshot, capture_output=True, encoding='utf-8',
                              errors='replace', timeout=300)
        tail = (proc.stdout + proc.stderr)[-4000:]
        data = json.loads(out.read_text(encoding='utf-8')) if out.is_file() else {'exitstatus': proc.returncode,
                                                                                    'reports': []}
    except subprocess.TimeoutExpired as exc:
        tail = f'STOPPED: the 300 s limit for one file passed ({exc})'
        data = {'exitstatus': 124, 'reports': []}
    print(_clean(tail))
    worst = max(worst, int(data['exitstatus']))
    for report in data['reports']:
        report['node'], report['failure'] = _clean(report['node']), _clean(report['failure'])
    results.append({'file': _clean(str(target)), **data, 'output_tail': _clean(tail)})
    if not args.keep_runs:
        shutil.rmtree(run, ignore_errors=True)

(HERE / 'results').mkdir(exist_ok=True)
(HERE / 'results' / f'{args.suite}-{rev[:8]}.json').write_text(json.dumps(
    {'revision': rev, 'suite': args.suite, 'exitstatus': worst, 'files': results}, indent=2), encoding='utf-8')
if args.clean:
    shutil.rmtree(snapshot, ignore_errors=True)
raise SystemExit(worst)
