"""Offline review 3: python tests/_review_w3br3/run.py REV [pytest arguments]."""
from __future__ import annotations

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
    revision = sys.argv[1] if len(sys.argv) > 1 else "97fd2ded"
    resolved = subprocess.check_output(["git", "rev-parse", "--verify", revision + "^{commit}"],
                                       cwd=REPO, text=True).strip()
    snapshot = HERE / ("snapshot-" + resolved[:12])
    if not snapshot.exists():
        archive = subprocess.check_output(["git", "archive", resolved, "src", "tests/harness"], cwd=REPO)
        snapshot.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(snapshot, filter="data")
    scratch = HERE / "scratch"
    scratch.mkdir(exist_ok=True)
    os.environ.update(TMP=str(scratch), TEMP=str(scratch), TMPDIR=str(scratch),
                      PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                      G6_HOME=str(scratch / "home"), G6_CLAUDE=str(HERE / "missing-program"),
                      G6_CODEX=str(HERE / "missing-program"), REVIEW_SNAPSHOT=str(snapshot),
                      REVIEW_REVISION=resolved)
    tempfile.tempdir = str(scratch)
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(snapshot / "src"), str(snapshot)]
    # git archive contains tests/harness, not the top-level package marker.
    # Bind that namespace explicitly so an installed package named tests cannot win.
    tests_package = ModuleType("tests")
    tests_package.__path__ = [str(snapshot / "tests")]
    sys.modules["tests"] = tests_package
    import pytest
    print("Production snapshot:", resolved, snapshot, flush=True)
    return pytest.main(["-c", str(HERE / "pytest.ini"), "--confcutdir", str(HERE),
                        "--basetemp", str(scratch / ("pytest-" + resolved[:12])),
                        str(HERE / "test_review.py"), "-ra", "-q", *sys.argv[2:]])


if __name__ == "__main__":
    raise SystemExit(main())
