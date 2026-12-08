"""Offline revision runner: python tests/_review_w4cfur1/run.py REV [pytest args].

All exports, bytecode, temporary homes, logs and pytest temp folders stay here.
Production AND the existing test kit come from git archive of the named revision.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from types import ModuleType
import uuid


def main():
    root = Path(__file__).resolve().parent
    repo = root.parents[1]
    revision = sys.argv[1]
    commit = subprocess.check_output(["git", "rev-parse", revision], cwd=repo, text=True).strip()
    exported = root / "_snapshots" / commit[:12]
    exported.mkdir(parents=True, exist_ok=True)
    archive = subprocess.check_output([
        "git", "archive", commit, "src", "tests/conftest.py",
        "tests/harness", "tests/workflow", "tests/metaharness/_rig.py",
        "tests/_review_w4cr1", "tests/_review_w4cr2", "tests/_review_w4cr3",
    ], cwd=repo)
    with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
        packed.extractall(exported, filter="data")
    probes = exported / "tests" / "_review_w4cfur1"
    probes.mkdir(exist_ok=True)
    for name in ("test_probes.py", "process_worker.py", "conftest.py", "temp_fixtures.py"):
        source = root / name
        if source.exists():
            (probes / name).write_bytes(source.read_bytes())
    temporary = root / "_tmp"
    temporary.mkdir(exist_ok=True)
    os.environ.update(TMP=str(temporary), TEMP=str(temporary), TMPDIR=str(temporary),
                      PYTHONDONTWRITEBYTECODE="1", G6_CLAUDE=str(root / "missing-host"),
                      G6_CODEX=str(root / "missing-host"))
    tempfile.tempdir = str(temporary)
    sys.dont_write_bytecode = True
    work = temporary / (commit[:8] + "-" + uuid.uuid4().hex[:8])
    work.mkdir()
    os.environ["W4CFUR1_TEMP"] = str(work)
    sys.path[:0] = [str(exported / "src"), str(exported)]
    tests = ModuleType("tests")
    tests.__path__ = [str(exported / "tests")]
    sys.modules["tests"] = tests
    os.environ["PYTHONPATH"] = os.pathsep.join(sys.path[:2])
    os.environ["W4CFUR1_EXPORT"] = str(exported)
    os.environ["W4CFUR1_REVISION"] = commit
    os.environ.update(W4CR3_EXPORT=str(exported), W4CR3_TEMP=str(work), W4CR3_REVISION=commit)
    os.environ.update(W4CR2_EXPORT=str(exported), W4CR2_TEMP=str(work), W4CR2_REVISION=commit)
    os.chdir(exported)
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(exported / "src"), g6.__file__
    print(f"Reviewing {commit}; production: {g6.__file__}", flush=True)
    import pytest
    arguments = sys.argv[2:]
    targets = [str(probes / "test_probes.py")]
    if "--regressions" in arguments:
        arguments.remove("--regressions")
        targets = [str(exported / "tests" / "harness" / "test_improvement_repair3.py"),
                   str(exported / "tests" / "_review_w4cr1" / "test_w4cr1_probes.py"),
                   str(exported / "tests" / "_review_w4cr2" / "test_probes.py"),
                   str(exported / "tests" / "_review_w4cr3" / "test_probes.py")]
        followup = exported / "tests" / "harness" / "test_improvement_fu.py"
        if followup.exists():
            targets.append(str(followup))
    return pytest.main(["-c", str(root / "pytest.ini"), "--confcutdir", str(exported / "tests"),
                        "-p", "tests._review_w4cfur1.temp_fixtures",
                        "--basetemp", str(work / "pytest"), "-v", "--tb=short",
                        *targets, *arguments])


if __name__ == "__main__":
    raise SystemExit(main())


