"""Offline named-revision review: python -B tests/_review_w4cfu2r1/run.py REV [pytest args]."""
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
    if not exported.exists():
        exported.mkdir(parents=True)
        archive = subprocess.check_output(["git", "archive", commit, "src", "tests"], cwd=repo)
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(exported, filter="data")
    if not (exported / "docs").exists():
        archive = subprocess.check_output(["git", "archive", commit, "docs", "pyproject.toml"], cwd=repo)
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(exported, filter="data")
    if "--restored" in sys.argv and not (exported / ".git").exists():
        # bound-frame tests require cwd to be a git top folder; no commit is made.
        subprocess.run(["git", "init", "-q", str(exported)], check=True, capture_output=True)
    # Review sources are always this review's current files, independent of REV.
    destination = exported / "tests" / root.name
    destination.mkdir(exist_ok=True)
    for source in root.glob("*.py"):
        (destination / source.name).write_bytes(source.read_bytes())
    temporary = root / "_tmp"
    temporary.mkdir(exist_ok=True)
    work = temporary / (commit[:8] + "-" + uuid.uuid4().hex[:8])
    work.mkdir()
    os.environ.update(TMP=str(temporary), TEMP=str(temporary), TMPDIR=str(temporary),
                      PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                      G6_CLAUDE=str(root / "missing-host"), G6_CODEX=str(root / "missing-host"))
    tempfile.tempdir = str(temporary)
    sys.dont_write_bytecode = True
    for prefix in ("W4CFU2R1", "W4CFUR3", "W4CFUR2", "W4CFUR1", "W4CR3", "W4CR2"):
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
    targets = [str(destination / "test_probes.py")]
    if "--restored" in arguments:
        arguments.remove("--restored")
        targets = [str(exported / "tests" / name) for name in (
            "workflow/test_decisions.py", "workflow/test_lifecycle.py", "workflow/test_session_store.py",
            "workflow/test_typed_writer.py", "workflow/test_typed_writer_units.py",
            "workflow/test_record_switch.py", "harness/test_session_frame.py")]
    if "--regressions" in arguments:
        arguments.remove("--regressions")
        targets = [str(exported / "tests" / name / filename) for name, filename in (
            ("_review_w4cr1", "test_w4cr1_probes.py"), ("_review_w4cr2", "test_probes.py"),
            ("_review_w4cr3", "test_probes.py"), ("_review_w4cfur1", "test_probes.py"),
            ("_review_w4cfur2", "test_probes.py"), ("_review_w4cfur3", "test_probes.py"),
            ("harness", "test_improvement_fu.py"), ("harness", "test_improvement_fu_repair1.py"),
            ("harness", "test_improvement_fu_repair2.py"), ("harness", "test_improvement_fu_repair3.py"),
            ("harness", "test_improvement_fu2_repair1.py"))]
    return pytest.main(["-c", str(root / "pytest.ini"), "--confcutdir", str(exported / "tests"),
                        "-p", "tests._review_w4cfu2r1.temp_fixtures", "--basetemp", str(work / "pytest"),
                        "-v", "--tb=short", *targets, *arguments])


if __name__ == "__main__":
    raise SystemExit(main())
