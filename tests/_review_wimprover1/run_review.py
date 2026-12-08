"""Offline revision-snapshot review. Usage: python run_review.py REV [pytest nodes/options]."""
import os
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
rev = sys.argv[1]
commit = subprocess.check_output(['git', 'rev-parse', rev], cwd=REPO, text=True).strip()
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
scratch = HERE / ('scratch-' + commit[:8])
scratch.mkdir(exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / 'src'), str(snapshot)]),
           PYTHONDONTWRITEBYTECODE='1', G6_DISABLE_LLM='1',
           FASTMCP_CHECK_FOR_UPDATES='off', FASTMCP_ENV_FILE=os.devnull,
           G6_CLAUDE=str(scratch / 'missing' / 'claude'), G6_CODEX=str(scratch / 'missing' / 'codex'),
           G6_HOME=str(scratch / 'home'), CLAUDE_CONFIG_DIR=str(scratch / 'claude'),
           TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch),
           REVIEW_SNAPSHOT=str(snapshot), REVIEW_SCRATCH=str(scratch))
args = sys.argv[2:] or ['test_adversarial.py']
command = [sys.executable, '-m', 'pytest', '--rootdir=' + str(snapshot),
           '--confcutdir=' + str(snapshot), '-p', 'no:tmpdir', '-p', 'review_fixtures', '-q', *args]
print('Revision:', commit, '\nSnapshot:', snapshot, flush=True)
result = subprocess.run(command, cwd=snapshot, env=env, capture_output=True, text=True)
label = hashlib.sha256(' '.join(args).encode()).hexdigest()[:8]
log = HERE / ('result-' + commit[:8] + '-' + label + '.txt')
log.write_text(result.stdout + result.stderr, encoding='utf-8')
print(result.stdout + result.stderr)
raise SystemExit(result.returncode)
