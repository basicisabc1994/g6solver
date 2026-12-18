"""Offline revision-bound review: python -B tests/_review_w3bfu3r1/run.py REV [pytest args].

Production (src/) is imported from `git archive REV src` extracted under this folder. Scratch goes
under REVIEW_SCRATCH_ROOT (or TMP). No learning, agent, network or model call is involved.
"""
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent


def main():
    revision = sys.argv[1] if len(sys.argv) > 1 else 'HEAD'
    resolved = subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', '--verify', revision + '^{commit}'],
                                       text=True).strip()
    snapshot = HERE / ('snapshot-' + resolved[:12])
    if not snapshot.exists():
        archive = subprocess.check_output(['git', '-C', str(REPO), 'archive', resolved, 'src'])
        snapshot.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(snapshot, filter='data')
    base = Path(os.environ.get('REVIEW_SCRATCH_ROOT') or os.environ.get('TMP') or tempfile.gettempdir())
    scratch = base / ('rv3-' + resolved[:12])
    scratch.mkdir(parents=True, exist_ok=True)
    os.environ.update(PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
                      REVIEW_SNAPSHOT=str(snapshot), REVIEW_REVISION=resolved, REVIEW_SCRATCH=str(scratch))
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(snapshot / 'src'), str(HERE)]
    import pytest
    print('Production snapshot:', resolved, snapshot, flush=True)
    return pytest.main(['-c', str(HERE / 'pytest.ini'), '--confcutdir', str(HERE), '-p', 'no:cacheprovider',
                        '--basetemp', str(scratch / 'bt'), str(HERE / 'test_review.py'), '-ra', '-q',
                        *sys.argv[2:]])


if __name__ == '__main__':
    raise SystemExit(main())
