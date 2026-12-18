"""Offline named-revision review 3 of w4c-fu5.

    python -B tests/_review_w4cfu5r3/run.py REV [--target NAME] [pytest args]

REV is any git revision; production (src/, tests/, docs/) is loaded from a git archive of it. This review's own
files are always copied from this folder, independent of REV. --target picks ONE file per process:
  findings (default)              tests/_review_w4cfu5r3/test_findings.py
  review:<file name>             another file of this review, e.g. review:test_approval_probes.py
  restored:<relative test path> an existing test file of REV, e.g. restored:workflow/test_decisions.py
The caller sets TMP/TEMP, G6_HOME, CLAUDE_CONFIG_DIR, CODEX_HOME, G6_CLAUDE/G6_CODEX and G6_DISABLE_LLM (see
run_one.ps1). W4CFU5R3_RUN names a fresh per-run folder (default: _tmp below this folder).
"""
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from types import ModuleType
import uuid


def main():
    root = Path(__file__).resolve().parent
    repo = root.parents[1]
    commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", sys.argv[1]], text=True).strip()
    needs_git = "restored:harness/test_session_frame.py" in sys.argv
    exported = Path(os.environ.get("W4CFU5R3_SNAPSHOTS") or (root / "_snapshots")) / (commit[:12] + ("-git" if needs_git else ""))
    if not (exported / "src").exists():
        exported.mkdir(parents=True, exist_ok=True)
        archive = subprocess.check_output(["git", "-C", str(repo), "archive", commit, "src", "tests", "docs",
                                           "pyproject.toml"])
        with tarfile.open(fileobj=io.BytesIO(archive)) as packed:
            packed.extractall(exported, filter="data")
    if needs_git and not (exported / ".git").exists():
        subprocess.run(["git", "init", "-q", str(exported)], check=True, capture_output=True)
    destination = exported / "tests" / root.name
    destination.mkdir(exist_ok=True)
    for source in root.glob("*.py"):
        (destination / source.name).write_bytes(source.read_bytes())
    run = Path(os.environ.get("W4CFU5R3_RUN") or (root / "_tmp" / (commit[:8] + "-" + uuid.uuid4().hex[:8])))
    work = run / "work"
    work.mkdir(parents=True, exist_ok=True)
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", G6_DISABLE_LLM="1")
    os.environ.setdefault("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    os.environ.setdefault("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    sys.dont_write_bytecode = True
    for prefix in ("W4CFU5R3", "W4CFU5R2", "W4CFU5R1", "W4CFU4R3", "W4CFU4R2", "W4CFU4R1", "W4CFU3R3", "W4CFU3R2", "W4CFU3R1", "W4CFU2R4", "W4CFU2R3", "W4CFU2R2", "W4CFU2R1", "W4CFUR3", "W4CFUR2", "W4CFUR1",
                   "W4CR3", "W4CR2"):
        os.environ.update({prefix + "_EXPORT": str(exported), prefix + "_TEMP": str(work),
                           prefix + "_REVISION": commit, prefix + "_REPO": str(repo)})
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
    target = "findings"
    if "--target" in arguments:
        at = arguments.index("--target")
        target = arguments[at + 1]
        del arguments[at:at + 2]
    if target == "findings":
        path = destination / "test_findings.py"
    elif target.startswith("review:"):
        path = destination / target.split(":", 1)[1]
    elif target.startswith("restored:"):
        path = exported / "tests" / target.split(":", 1)[1]
    else:
        raise SystemExit(f"unknown target {target}")
    if os.environ.get("W4CFU5R3_K"):
        arguments += ["-k", os.environ["W4CFU5R3_K"]]
    if not any(a.startswith("--basetemp") for a in arguments):
        arguments += ["--basetemp", str(run / "bt")]
    return pytest.main(["-c", str(root / "pytest.ini"), "--confcutdir", str(exported / "tests"),
                        "-p", "tests._review_w4cfu5r3.temp_fixtures", "-v", "--tb=short", str(path), *arguments])


if __name__ == "__main__":
    raise SystemExit(main())
