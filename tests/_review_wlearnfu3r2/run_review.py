"""Offline named-revision review runner (review wlearn-fu3 2).

    python tests/_review_wlearnfu3r2/run_review.py REV [--suite=fu3r2|fu3r1|repair|fu2r3|fu2r2|fu2r1|fu4|fu3|fu2|fu1|lane|r1|r2|r3]
                                                       [--only=NAME] [pytest args]

fu3r2 (default) runs this review's cases; repair runs REV's own tests/core/test_wire_learn_fu3_repair1.py and _repair2.py;
fu3r1, fu2r3, fu2r2,
fu2r1, fu4, fu3, fu2, fu1 and r1..r3 run the earlier reviewers' cases, each as REV's own tree has them (regression
evidence only); lane runs the lane's own wire-learn files as they are at REV (the same list as review fu2r3's runner).
Production is loaded from `git archive REV src tests pyproject.toml` extracted under this folder. Each test file runs
in its own process (at most 300 s) with fresh CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, G6_WORKFORCE_DB_DIR, TMP and TEMP
folders under runs/, G6_CLAUDE and G6_CODEX pointing at a missing program, G6_DISABLE_LLM=1, and git reading no user
or system configuration. Logs: results_<suite>_<rev8>.txt.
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
SUITES = {"fu3r2", "fu3r1", "repair", "fu2r3", "fu2r2", "fu2r1", "fu4", "fu3", "fu2", "fu1", "lane", "r1", "r2", "r3"}
LANE = ("harness/test_wire_learn_repair1.py", "harness/test_wire_learn_repair2.py", "harness/test_wire_learn_repair3.py",
        "harness/test_wire_learn_fu_repair1.py", "harness/test_wire_learn_fu_repair2.py",
        "harness/test_wire_learn_fu_repair3.py", "harness/test_wire_learn_fu_repair3c.py",
        "harness/test_wire_learn_fu_repair3f.py", "harness/test_wire_learn_fu_repair3g.py",
        "harness/test_wire_learn_fu_repair3h.py", "harness/test_wire_learn_fu2_repair1.py",
        "harness/test_wire_learn_fu2_repair2c.py", "harness/test_wire_learn_fu2_repair2c3.py",
        "harness/test_wire_learn_fu2_repair3.py", "core/test_wire_learn_fu2_repair2.py",
        "core/test_wire_learn_fu2_repair3c4.py", "core/test_consent_binding.py")

args = sys.argv[2:]
suite, only = "fu3r2", ""
for arg in args[:]:
    if arg.startswith("--suite="):
        suite = arg.split("=", 1)[1]
        args.remove(arg)
    elif arg.startswith("--only="):
        only = arg.split("=", 1)[1]
        args.remove(arg)
assert suite in SUITES, suite
rev = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "--verify", sys.argv[1] + "^{commit}"],
                              text=True).strip()
snapshot = HERE / ("snapshot_" + rev[:8])
if not (snapshot / "pyproject.toml").exists():
    snapshot.mkdir(exist_ok=True)
    archive = HERE / (rev[:8] + ".tar")
    with archive.open("wb") as output:
        subprocess.run(["git", "-C", str(ROOT), "archive", rev, "src", "tests", "pyproject.toml"], stdout=output,
                       check=True)
    with tarfile.open(archive) as source:
        source.extractall(snapshot, filter="data")
    archive.unlink()

paths = [str(snapshot / "src"), str(snapshot)]
if suite == "lane":
    files = [f for f in (snapshot / "tests" / rel for rel in LANE) if f.exists()]
elif suite == "repair":
    files = [f for f in (snapshot / "tests" / "core" / ("test_wire_learn_fu3_repair%d.py" % n) for n in (1, 2)) if f.exists()]
else:
    case_dir = snapshot / "tests" / ("_review_wlearn" + suite + "_cases")
    shutil.rmtree(case_dir, ignore_errors=True)
    case_dir.mkdir()
    source = HERE / "cases" if suite == "fu3r2" else snapshot / "tests" / ("_review_wlearn" + suite) / "cases"
    for case in source.glob("*.py"):
        shutil.copyfile(case, case_dir / case.name)
    files = sorted(case_dir.glob("test_*.py"))
    if suite not in ("r1", "r2", "r3"):
        paths.append(str(case_dir))
if only:
    files = [f for f in files if only in f.name]

log_lines = ["REVISION=" + rev, "SUITE=" + suite]
worst = 0
for test_file in files:
    run = HERE / "runs" / uuid.uuid4().hex[:6]  # short: git refuses long paths
    for sub in ("claude", "codex", "home", "tmp", "wfdb"):
        (run / sub).mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("G6_", "CLAUDE", "CODEX", "ANTHROPIC", "OPENAI"))}
    env.update(PYTHONPATH=os.pathsep.join(paths), PYTHONDONTWRITEBYTECODE="1",
               TEMP=str(run / "tmp"), TMP=str(run / "tmp"), TMPDIR=str(run / "tmp"), G6_HOME=str(run / "home"),
               G6_WORKFORCE_DB_DIR=str(run / "wfdb"),
               CLAUDE_CONFIG_DIR=str(run / "claude"), CODEX_HOME=str(run / "codex"),
               G6_CLAUDE=NO_HOST, G6_CODEX=NO_HOST, G6_DISABLE_LLM="1", G6_LLM_PROVIDER="", G6_LLM_MODEL="",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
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
    print(block[-4000:])
    log_lines.append(block)
log = HERE / f"results_{suite}_{rev[:8]}.txt"
with log.open("w", encoding="utf-8", newline="\n") as handle:
    handle.write("\n".join(log_lines) + "\n")
print("Saved:", log)
sys.exit(worst)
