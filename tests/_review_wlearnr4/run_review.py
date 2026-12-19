"""Offline named-revision review. All snapshots, state and logs stay in this folder.

python tests/_review_wlearnr4/run_review.py REV [--suite=r1|r2|r3|repairs|r4] [pytest args]
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
args = sys.argv[2:]
suite = "r4"
for arg in args[:]:
    if arg.startswith("--suite="):
        suite = arg.split("=", 1)[1]
        args.remove(arg)
assert suite in {"r1", "r2", "r3", "r4", "repairs"}
rev = subprocess.check_output(["git", "rev-parse", "--verify", sys.argv[1] + "^{commit}"], cwd=ROOT, text=True).strip()
snapshot = HERE / ("snapshot_" + rev[:8])
snapshot.mkdir(exist_ok=True)
if not (snapshot / "pyproject.toml").exists():
    archive = HERE / (rev[:8] + ".tar")
    with archive.open("wb") as output:
        subprocess.run(["git", "archive", rev, "src", "tests", "pyproject.toml"], cwd=ROOT, stdout=output, check=True)
    with tarfile.open(archive) as source:
        source.extractall(snapshot, filter="data")
case_dir = snapshot / "tests" / ("_review_wlearn" + suite + "_cases")
case_dir.mkdir(exist_ok=True)
source = HERE / "cases" if suite in {"r4", "repairs"} else HERE.parent / ("_review_wlearn" + suite) / "cases"
for case in source.glob("*.py"):
    shutil.copyfile(case, case_dir / case.name)
if suite == "repairs":
    selected = [str(snapshot / "tests/harness" / ("test_wire_learn_repair" + str(n) + ".py"))
                for n in (1, 2, 3) if (snapshot / "tests/harness" / ("test_wire_learn_repair" + str(n) + ".py")).exists()]
else:
    selected = [str(case_dir)]
runtime = HERE / ("runtime_" + rev[:8]) / suite
runtime.mkdir(parents=True, exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join((str(snapshot / "src"), str(snapshot))), PYTHONDONTWRITEBYTECODE="1",
           TEMP=str(runtime), TMP=str(runtime), TMPDIR=str(runtime), G6_HOME=str(runtime / "home"),
           CODEX_HOME=str(runtime / "codex"), CLAUDE_CONFIG_DIR=str(runtime / "claude"),
           G6_CLAUDE=str(runtime / "missing/claude"), G6_CODEX=str(runtime / "missing/codex"),
           G6_LLM_PROVIDER="", G6_LLM_MODEL="")
command = [sys.executable, "-m", "pytest", "--confcutdir=" + str(snapshot),
           "-p", "no:cacheprovider", *selected, "-q", "-ra", *args]
result = subprocess.run(command, cwd=snapshot, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
log = HERE / ("results_" + suite + "_" + rev[:8] + ".txt")
log.write_text("REVISION=" + rev + "\nCOMMAND=" + repr(command) + "\n" + result.stdout, encoding="utf-8")
print(result.stdout)
print("Saved:", log)
sys.exit(result.returncode)
