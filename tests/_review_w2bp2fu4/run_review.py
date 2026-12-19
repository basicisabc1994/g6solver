"""Offline named-revision runner; every test has a hard process watchdog."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
commit = subprocess.check_output(['git', 'rev-parse', '--verify', sys.argv[1] + '^{commit}'], cwd=ROOT, text=True).strip()
snapshot = HERE / ('snapshot-' + commit[:12])
snapshot.mkdir(exist_ok=True)
archive = HERE / (commit[:12] + '.tar')
if not (snapshot / 'pyproject.toml').exists():
    with archive.open('wb') as out:
        subprocess.run(['git', 'archive', commit, 'src', 'tests', 'docs', 'pyproject.toml', 'README.md', 'AGENT_GUIDE.md'],
                       cwd=ROOT, stdout=out, check=True)
    with tarfile.open(archive) as stream:
        stream.extractall(snapshot, filter='data')
# Base predates fu fixtures. Copy review-only support, never production, from
# this checkout so identical counterexamples apply to both named revisions.
for name in ('_review_w2bp2fu1', '_review_w2bp2fu2', '_review_w2bp2fu3'):
    dest = snapshot / 'tests' / name
    dest.mkdir(exist_ok=True)
    for path in (ROOT / 'tests' / name).glob('*.py'):
        shutil.copyfile(path, dest / path.name)
dest = snapshot / 'tests' / HERE.name
dest.mkdir(exist_ok=True)
for path in HERE.glob('*.py'):
    shutil.copyfile(path, dest / path.name)
temp = HERE / ('runtime-' + commit[:8] + '-' + uuid4().hex[:8])
temp.mkdir()
env = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
    PYTHONPATH=os.pathsep.join([str(snapshot / 'src'), str(snapshot)]),
    TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp),
    G6_HOME=str(temp / 'g6'), CODEX_HOME=str(temp / 'codex'), CLAUDE_CONFIG_DIR=str(temp / 'claude'),
    G6_CODEX=str(temp / 'missing' / 'codex'), G6_CLAUDE=str(temp / 'missing' / 'claude'),
    G6_LLM_PROVIDER='none', G6_DISABLE_LLM='1')
for key in ('G6_HOME', 'CODEX_HOME', 'CLAUDE_CONFIG_DIR'):
    Path(env[key]).mkdir()
bootstrap = ("import sys,types,pathlib; p=types.ModuleType('tests'); "
    "p.__path__=[str(pathlib.Path.cwd()/'tests')]; sys.modules['tests']=p; "
    "import pytest; sys.exit(pytest.main(sys.argv[1:]))")
args = sys.argv[2:]
if not args or not any('test_' in arg for arg in args):
    raise SystemExit('Name a test file explicitly')
print('REVISION', commit, 'SNAPSHOT', snapshot, flush=True)
try:
    result = subprocess.run([sys.executable, '-c', bootstrap, '--confcutdir=' + str(snapshot),
        '--basetemp=' + str(temp / 'pytest'), '-p', 'tests._review_w2bp2fu4.review_fixtures', *args],
        cwd=snapshot, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding='utf-8', timeout=1200)
    output, status = result.stdout, result.returncode
except subprocess.TimeoutExpired as exc:
    output, status = str(exc.stdout), 124
log = HERE / ('result-' + commit[:12] + '-' + temp.name + '.txt')
log.write_text(output, encoding='utf-8')
print(output)
print('LOG', log)
sys.exit(status)
