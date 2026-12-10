"""Offline snapshot runner: python tests/_review_wimpfu2r1/run_review.py REV [nodes/options]."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace')

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
commit = subprocess.check_output(['git', 'rev-parse', sys.argv[1]], cwd=REPO, text=True).strip()
snapshot = HERE / ('snapshot-' + commit[:8])
snapshot.mkdir(exist_ok=True)
archive = HERE / (commit[:8] + '.tar')
if not (snapshot / 'src').exists():
    subprocess.run(['git', 'archive', commit, 'src', 'tests', 'pyproject.toml', '-o', str(archive)],
                   cwd=REPO, check=True)
    with tarfile.open(archive) as source:
        source.extractall(snapshot, filter='data')
for test in HERE.glob('test_*.py'):
    shutil.copy2(test, snapshot / test.name)
for name in ('test_adversarial.py', 'test_crashcuts.py'):
    shutil.copy2(REPO / 'tests' / '_review_wimpfua3' / name, snapshot / name)
for name in ('test_wire_improve_fu2_repair1c.py', 'test_wire_improve_fu2_repair1c2.py'):
    source = snapshot / 'tests' / 'allowance' / name
    if source.exists():
        shutil.copy2(source, snapshot / ('regression_' + name))
# Prior review runners put their files at snapshot root to avoid changing their
# fixture assumptions through archived tests/conftest.py.
for prior in ('_review_wimprover1', '_review_wimprover2', '_review_wimprover3', '_review_wimprover4', '_review_wimpfua1'):
    for test in (snapshot / 'tests' / prior).glob('test_*.py'):
        shutil.copy2(test, snapshot / ('regression_' + prior + '_' + test.name))
shutil.copy2(HERE / 'review_fixtures.py', snapshot / 'review_fixtures.py')
for test in (snapshot / 'tests' / 'core').glob('test_wire_improve_fu_repair3*.py'):
    shutil.copy2(test, snapshot / ('regression_core_' + test.name))
source = snapshot / 'tests' / 'core' / 'test_wire_improve_fu2_repair1.py'
if source.exists():
    shutil.copy2(source, snapshot / ('regression_core_' + source.name))
scratch = HERE / ('scratch-' + commit[:8])
scratch.mkdir(exist_ok=True)
home = scratch / 'process-home'
home.mkdir(exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / 'src'), str(snapshot)]),
           PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8', G6_DISABLE_LLM='1',
           FASTMCP_CHECK_FOR_UPDATES='off', FASTMCP_ENV_FILE=os.devnull,
           G6_CLAUDE=str(scratch / 'missing' / 'claude'), G6_CODEX=str(scratch / 'missing' / 'codex'),
           G6_HOME=str(home / 'g6'), CLAUDE_CONFIG_DIR=str(home / 'claude'), CODEX_HOME=str(home / 'codex'),
           HOME=str(home), USERPROFILE=str(home), APPDATA=str(home), LOCALAPPDATA=str(home),
           TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch),
           REVIEW_SNAPSHOT=str(snapshot), REVIEW_SCRATCH=str(scratch))
for name in ('G6_METAHARNESS', 'G6_LLM_PROVIDER', 'G6_LLM_MODEL', 'G6_MCP_SENSITIVE'):
    env.pop(name, None)
args = sys.argv[2:] or ['test_review.py']
if all(arg.startswith('-') for arg in args):
    args = ['test_review.py', *args]
command = [sys.executable, '-m', 'pytest', '--rootdir=' + str(snapshot),
           '--confcutdir=' + str(snapshot), '-p', 'no:tmpdir', '-p', 'review_fixtures',
           '-o', 'cache_dir=' + str(scratch / 'pytest-cache'), '-q', '--tb=short', *args]
print('Revision:', commit, flush=True)
result = subprocess.run(command, cwd=snapshot, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900)
label = hashlib.sha256(' '.join(args).encode()).hexdigest()[:8]
log = HERE / ('result-' + commit[:8] + '-' + label + '.txt')
def sanitise(value):
    import re
    for raw, label in ((str(REPO), '<worktree>'), (os.environ.get('USERPROFILE', ''), '<user-home>')):
        if raw:
            pattern = r'[\\/]+'.join(re.escape(part) for part in re.split(r'[\\/]', raw))
            value = re.sub(pattern, lambda _: label, value, flags=re.I)
    return value
log.write_text(sanitise(result.stdout + result.stderr), encoding='utf-8')
print(sanitise(result.stdout + result.stderr))
raise SystemExit(result.returncode)
