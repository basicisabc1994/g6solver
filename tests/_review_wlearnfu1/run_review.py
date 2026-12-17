"""Offline named-revision review runner (review wlearn-fu 1).

    python tests/_review_wlearnfu1/run_review.py REV [--suite=fu1|lane|r1|r2|r3] [--only=NAME] [pytest args]

fu1 (default) runs this review's cases; lane runs the lane's own tests/harness/test_wire_learn_repair{1,2,3}.py and
test_wire_learn_fu_repair1.py as they are at REV; r1..r3 run the earlier reviewers' cases (regression evidence only).
Production is loaded from `git archive REV src tests pyproject.toml` extracted under this folder. Each test file runs
in its own process (at most 300 s) with fresh CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and TEMP folders under
runs/, G6_CLAUDE and G6_CODEX pointing at a missing program and G6_DISABLE_LLM=1. Logs: results_<suite>_<rev8>.txt.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
NO_HOST = r"C:\nonexistent\g6-no-host.exe"
args = sys.argv[2:]
suite, only = "fu1", ""
for arg in args[:]:
    if arg.startswith("--suite="):
        suite = arg.split("=", 1)[1]
        args.remove(arg)
    elif arg.startswith("--only="):
        only = arg.split("=", 1)[1]
        args.remove(arg)
assert suite in {"fu1", "lane", "r1", "r2", "r3"}, suite
rev = subprocess.check_output(["git", "rev-parse", "--verify", sys.argv[1] + "^{commit}"], cwd=ROOT, text=True).strip()
snapshot = HERE / ("snapshot_" + rev[:8])
if not (snapshot / "pyproject.toml").exists():
    snapshot.mkdir(exist_ok=True)
    archive = HERE / (rev[:8] + ".tar")
    with archive.open("wb") as output:
        subprocess.run(["git", "archive", rev, "src", "tests", "pyproject.toml"], cwd=ROOT, stdout=output, check=True)
    with tarfile.open(archive) as source:
        source.extractall(snapshot, filter="data")
    archive.unlink()

paths = [str(snapshot / "src"), str(snapshot)]
if suite == "lane":
    harness = snapshot / "tests" / "harness"
    files = [harness / name for name in ("test_wire_learn_repair1.py", "test_wire_learn_repair2.py",
                                         "test_wire_learn_repair3.py", "test_wire_learn_fu_repair1.py")
             if (harness / name).exists()]
else:
    case_dir = snapshot / "tests" / ("_review_wlearn" + suite + "_cases")
    case_dir.mkdir(exist_ok=True)
    source = HERE / "cases" if suite == "fu1" else HERE.parent / ("_review_wlearn" + suite) / "cases"
    for case in source.glob("*.py"):
        shutil.copyfile(case, case_dir / case.name)
    files = sorted(case_dir.glob("test_*.py"))
    if suite == "fu1":
        paths.append(str(case_dir))
if only:
    files = [f for f in files if only in f.name]

log_lines = ["REVISION=" + rev, "SUITE=" + suite]
worst = 0
for test_file in files:
    run = HERE / "runs" / uuid.uuid4().hex[:6]  # short: git refuses long paths
    for sub in ("claude", "codex", "home", "tmp"):
        (run / sub).mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("G6_", "CLAUDE", "CODEX", "ANTHROPIC", "OPENAI"))}
    env.update(PYTHONPATH=os.pathsep.join(paths), PYTHONDONTWRITEBYTECODE="1",
               TEMP=str(run / "tmp"), TMP=str(run / "tmp"), TMPDIR=str(run / "tmp"), G6_HOME=str(run / "home"),
               CLAUDE_CONFIG_DIR=str(run / "claude"), CODEX_HOME=str(run / "codex"),
               G6_CLAUDE=NO_HOST, G6_CODEX=NO_HOST, G6_DISABLE_LLM="1", G6_LLM_PROVIDER="", G6_LLM_MODEL="")
    command = [sys.executable, "-X", "utf8", "-B", "-m", "pytest", str(test_file), "-q", "-ra", "-p", "no:cacheprovider",
               "--basetemp", str(run / "bt"), "--confcutdir=" + str(snapshot), *args]
    try:
        result = subprocess.run(command, cwd=snapshot, env=env, text=True, encoding="utf-8", errors="replace",
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        out, code = result.stdout, result.returncode
    except subprocess.TimeoutExpired as exc:
        out, code = (exc.stdout or "") if isinstance(exc.stdout, str) else "", 124
        out += "\nTIMEOUT after 300 s"
    worst = max(worst, code)
    block = f"===== {test_file.relative_to(snapshot).as_posix()} (exit {code}, runs/{run.name})\n{out}"
    print(block)
    log_lines.append(block)
log = HERE / f"results_{suite}_{rev[:8]}.txt"
log.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
print("Saved:", log)
sys.exit(worst)
