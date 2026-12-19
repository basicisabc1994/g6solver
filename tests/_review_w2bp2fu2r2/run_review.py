"""Offline named-revision runner; all generated state stays in this review folder."""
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
if not (snapshot / 'pyproject.toml').exists():
    archive = HERE / (commit[:12] + '.tar')
    with archive.open('wb') as out:
        subprocess.run(['git', 'archive', commit, 'src', 'tests', 'docs', 'pyproject.toml', 'README.md', 'AGENT_GUIDE.md'],
                       cwd=ROOT, stdout=out, check=True)
    with tarfile.open(archive) as stream:
        stream.extractall(snapshot, filter='data')
for source in (ROOT / 'tests').glob('_review_w2bp2*'):
    if not source.is_dir():
        continue
    dest = snapshot / 'tests' / source.name
    dest.mkdir(exist_ok=True)
    for path in source.glob('*.py'):
        shutil.copyfile(path, dest / path.name)
runtime = HERE / ('runtime-' + commit[:8] + '-' + uuid4().hex[:8])
runtime.mkdir()
env = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
    PYTHONPATH=os.pathsep.join([str(snapshot / 'src'), str(snapshot)]),
    TMP=str(runtime), TEMP=str(runtime), TMPDIR=str(runtime),
    G6_HOME=str(runtime / 'g6'), CODEX_HOME=str(runtime / 'codex'), CLAUDE_CONFIG_DIR=str(runtime / 'claude'),
    G6_CODEX=str(runtime / 'missing' / 'codex'), G6_CLAUDE=str(runtime / 'missing' / 'claude'),
    G6_LLM_PROVIDER='none', G6_DISABLE_LLM='1')
for key in ('G6_HOME', 'CODEX_HOME', 'CLAUDE_CONFIG_DIR'):
    Path(env[key]).mkdir()
bootstrap = ("import sys,types,pathlib; p=types.ModuleType('tests'); "
    "p.__path__=[str(pathlib.Path.cwd()/'tests')]; sys.modules['tests']=p; "
    "import pytest; sys.exit(pytest.main(sys.argv[1:]))")
args = sys.argv[2:]
if not args or not any('test_' in arg for arg in args):
    raise SystemExit('Name a test file explicitly')
print('REVISION', commit, flush=True)
try:
    result = subprocess.run([sys.executable, '-c', bootstrap, '--confcutdir=' + str(snapshot),
        '--basetemp=' + str(runtime / 'pytest'), '-p', 'no:cacheprovider',
        '-p', 'tests._review_w2bp2fu2r2.review_fixtures', *args], cwd=snapshot, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', timeout=1200)
    output, status = result.stdout, result.returncode
except subprocess.TimeoutExpired as exc:
    output, status = str(exc.stdout), 124
# Persist only sanitised diagnostics, never a workstation path or user name.
for path, label in ((snapshot, '<snapshot>'), (ROOT, '<worktree>')):
    for spelling in (str(path), path.as_posix(), str(path).replace('\\', '\\\\')):
        output = output.replace(spelling, label)
for key in ('USERPROFILE', 'USERNAME'):
    if os.environ.get(key):
        output = output.replace(os.environ[key], '<local>')
log = HERE / ('result-' + commit[:12] + '-' + runtime.name + '.txt')
log.write_text(output, encoding='utf-8')
print(output)
print('LOG', log.relative_to(ROOT))
sys.exit(status)

