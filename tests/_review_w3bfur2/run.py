"""Offline, revision-bound review: python -B tests/_review_w3bfur2/run.py REV [pytest args]."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from types import ModuleType

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent


def main():
    revision = sys.argv[1] if len(sys.argv) > 1 else '40b51c28'
    resolved = subprocess.check_output(['git', 'rev-parse', '--verify', revision + '^{commit}'],
                                       cwd=REPO, text=True).strip()
    snapshot = HERE / ('snapshot-' + resolved[:12])
    if not snapshot.exists():
        archive = subprocess.check_output(['git', 'archive', resolved, 'src', 'tests/harness',
                                          'tests/_review_w3br1', 'tests/_review_w3br2',
                                          'tests/_review_w3br3', 'tests/_review_w3bfur1'], cwd=REPO)
        snapshot.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(snapshot, filter='data')
    scratch = HERE / 'scratch'
    scratch.mkdir(exist_ok=True)
    os.environ.update(TMP=str(scratch), TEMP=str(scratch), TMPDIR=str(scratch),
                      PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
                      G6_HOME=str(scratch / 'home'), G6_CLAUDE=str(HERE / 'missing-program'),
                      G6_CODEX=str(HERE / 'missing-program'), REVIEW_SNAPSHOT=str(snapshot),
                      REVIEW_REVISION=resolved)
    # The builder's subprocess loads ancestor conftests; bind their g6 import too.
    os.environ['PYTHONPATH'] = str(snapshot / 'src')
    tempfile.tempdir = str(scratch)
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(snapshot / 'src'), str(snapshot), str(HERE)]
    package = ModuleType('tests')
    package.__path__ = [str(snapshot / 'tests')]
    sys.modules['tests'] = package
    import pytest
    print('Production snapshot:', resolved, snapshot, flush=True)
    return pytest.main(['-c', str(HERE / 'pytest.ini'), '--confcutdir', str(HERE),
                        str(HERE / 'test_review.py'), str(HERE / 'test_regressions.py'),
                        '-ra', '-q', *sys.argv[2:]])


if __name__ == '__main__':
    raise SystemExit(main())
