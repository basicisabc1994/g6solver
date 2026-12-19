"""Offline review: python tests/_review_limstopfu3r4/run.py REV [pytest args]."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
revision = sys.argv[1]
sha = subprocess.check_output(['git', 'rev-parse', revision], cwd=REPO, text=True).strip()
snapshot = HERE / 'snapshots' / sha
snapshot.mkdir(parents=True, exist_ok=True)
archive = subprocess.check_output(['git', 'archive', sha, 'src'], cwd=REPO)
with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
    tar.extractall(snapshot, filter='data')
env = os.environ.copy()
env.update(PYTHONPATH=str(snapshot / 'src') + os.pathsep + str(HERE),
           PYTHONDONTWRITEBYTECODE='1', G6_HOME=str(HERE / 'bootstrap-home'),
           G6_CLAUDE=str(HERE / 'missing-program'), G6_CODEX=str(HERE / 'missing-program'),
           REVIEW_REVISION=sha, PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
           TEMP=str(HERE / 'temp'), TMP=str(HERE / 'temp'))
(HERE / 'temp').mkdir(exist_ok=True)
print('SNAPSHOT', sha, flush=True)
args = sys.argv[2:]
if not any(arg.endswith('.py') or '.py::' in arg for arg in args):
    args.insert(0, str(HERE / 'test_review.py'))
sys.exit(subprocess.call([sys.executable, '-B', '-m', 'pytest', '-c', str(HERE / 'pytest.ini'),
                         '--confcutdir', str(HERE), *args], cwd=HERE, env=env))
