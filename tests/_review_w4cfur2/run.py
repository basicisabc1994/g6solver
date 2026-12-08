"""Offline revision runner: python -B tests/_review_w4cfur2/run.py REV [pytest args]."""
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
    commit = subprocess.check_output(["git", "rev-parse", sys.argv[1]], cwd=repo, text=True).strip()
    exported = root / "_snapshots" / commit[:12]
    exported.mkdir(parents=True, exist_ok=True)
    archive = subprocess.check_output([
        "git", "archive", commit, "src", "tests/conftest.py", "tests/harness",
        "tests/workflow", "tests/metaharness/_rig.py", "tests/_review_w4cr1",
        "tests/_review_w4cr2", "tests/_review_w4cr3",
    ], cwd=repo)
    with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
        packed.extractall(exported, filter="data")
    probes = exported / "tests" / "_review_w4cfur2"
    probes.mkdir(exist_ok=True)
    for name in ("test_probes.py", "test_exploratory.py", "process_worker.py", "crash_worker.py", "temp_fixtures.py"):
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
    for prefix in ("W4CFUR2", "W4CFUR1", "W4CR3", "W4CR2"):
        os.environ.update({prefix + "_EXPORT": str(exported), prefix + "_TEMP": str(work),
                           prefix + "_REVISION": commit})
    sys.path[:0] = [str(exported / "src"), str(exported)]
    tests = ModuleType("tests")
    tests.__path__ = [str(exported / "tests")]
    sys.modules["tests"] = tests
    os.environ["PYTHONPATH"] = os.pathsep.join(sys.path[:2])
    os.chdir(exported)
    import g6
    assert Path(g6.__file__).resolve().is_relative_to(exported / "src"), g6.__file__
    print(f"Reviewing {commit}; production: {g6.__file__}", flush=True)
    import pytest
    arguments = sys.argv[2:]
    targets = [str(probes / "test_probes.py")]
    if "--exploratory" in arguments:
        arguments.remove("--exploratory")
        targets = [str(probes / "test_exploratory.py")]
    if "--regressions" in arguments:
        arguments.remove("--regressions")
        # Prior review sources stay unchanged; they are evidence, not review 2 output.
        prior = exported / "tests" / "_review_w4cfur1"
        prior.mkdir(exist_ok=True)
        for source in (root.parent / "_review_w4cfur1").glob("*.py"):
            (prior / source.name).write_bytes(source.read_bytes())
        targets = [str(prior / "test_probes.py"),
                   str(exported / "tests" / "_review_w4cr3" / "test_probes.py"),
                   str(exported / "tests" / "harness" / "test_improvement_fu.py")]
        repair = exported / "tests" / "harness" / "test_improvement_fu_repair1.py"
        if repair.exists():
            targets.append(str(repair))
    return pytest.main(["-c", str(root / "pytest.ini"), "--confcutdir", str(exported / "tests"),
                        "-p", "tests._review_w4cfur2.temp_fixtures", "--basetemp", str(work / "pytest"),
                        "-v", "--tb=short", *targets, *arguments])


if __name__ == "__main__":
    raise SystemExit(main())
