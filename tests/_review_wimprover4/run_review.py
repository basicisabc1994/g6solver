"""Offline snapshot runner: python tests/_review_wimprover4/run_review.py REV [nodes/options].

Prior reviews are copied unchanged from the archive to snapshot root. Run them as
test_statusline.py test_credit.py test_malformed.py test_adversarial.py test_safety.py.
Repair 3: regression_repair3.py. Review 3: regression3_test_transactions.py
regression3_test_boundaries.py. These remain regression evidence only.
This runner writes only under review 4. No pytest basetemp/ACL changes are needed.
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
# Run unchanged prior-review tests at snapshot root, exactly as their runners do.
# Running them inside archived tests/ would introduce tests/conftest.py's extra
# home fixtures and change their assumed CLAUDE_CONFIG_DIR.
for prior in ('_review_wimprover1', '_review_wimprover2'):
    for test in (snapshot / 'tests' / prior).glob('test_*.py'):
        shutil.copy2(test, snapshot / test.name)
for test in (snapshot / 'tests' / '_review_wimprover3').glob('test_*.py'):
    shutil.copy2(test, snapshot / ('regression3_' + test.name))
repair = snapshot / 'tests' / 'core' / 'test_wire_improve_repair3.py'
if repair.exists():
    shutil.copy2(repair, snapshot / 'regression_repair3.py')
shutil.copy2(HERE / 'review_fixtures.py', snapshot / 'review_fixtures.py')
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
args = sys.argv[2:] or ['test_review4.py']
command = [sys.executable, '-m', 'pytest', '--rootdir=' + str(snapshot),
           '--confcutdir=' + str(snapshot), '-p', 'no:tmpdir', '-p', 'review_fixtures',
           '-o', 'cache_dir=' + str(scratch / 'pytest-cache'), '-q', '--tb=short', *args]
print('Revision:', commit, '\nSnapshot:', snapshot, flush=True)
result = subprocess.run(command, cwd=snapshot, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
label = hashlib.sha256(' '.join(args).encode()).hexdigest()[:8]
log = HERE / ('result-' + commit[:8] + '-' + label + '.txt')
log.write_text(result.stdout + result.stderr, encoding='utf-8')
print(result.stdout + result.stderr)
raise SystemExit(result.returncode)
