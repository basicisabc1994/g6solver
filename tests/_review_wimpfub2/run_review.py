"""Offline snapshot runner: python tests/_review_wimpfub2/run_review.py REV [nodes/options].

repair1.py is the archived repair suite; regression4.py is the prior lane's review.
All archives, logs, homes and temporary files stay below this directory.
Every pytest case has a 45-second process kill timer in review_fixtures.py.
"""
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
shutil.copy2(HERE / 'review_fixtures.py', snapshot / 'review_fixtures.py')
for relative, name in [('tests/metaharness/test_wire_improve_fu_b_repair1.py', 'repair1.py'),
                       ('tests/_review_wimprover4/test_review4.py', 'regression4.py')]:
    source = snapshot / relative
    if source.exists():
        shutil.copy2(source, snapshot / name)
for prior in ('_review_wimprover1', '_review_wimprover2'):
    for source in (snapshot / 'tests' / prior).glob('test_*.py'):
        shutil.copy2(source, snapshot / source.name)
for source in (snapshot / 'tests' / '_review_wimprover3').glob('test_*.py'):
    shutil.copy2(source, snapshot / ('regression3_' + source.name))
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
args = sys.argv[2:] or ['test_boundary.py', 'test_credit_history.py']
command = [sys.executable, '-m', 'pytest', '--rootdir=' + str(snapshot),
           '--confcutdir=' + str(snapshot), '-p', 'no:tmpdir', '-p', 'review_fixtures',
           '-o', 'cache_dir=' + str(scratch / 'pytest-cache'), '-q', '--tb=short', *args]
print('Revision:', commit, '\nSnapshot:', snapshot, flush=True)
label = hashlib.sha256(' '.join(args).encode()).hexdigest()[:8]
log = HERE / ('result-' + commit[:8] + '-' + label + '.txt')
with log.open('w', encoding='utf-8') as output:
    result = subprocess.run(command, cwd=snapshot, env=env, stdout=output, stderr=subprocess.STDOUT)
print(log.read_text(encoding='utf-8', errors='replace'))
raise SystemExit(result.returncode)
