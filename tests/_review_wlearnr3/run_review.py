"""Offline revision snapshot: python tests/_review_wlearnr3/run_review.py REV [pytest args].

Use --suite=r1, --suite=r2 or --suite=repairs for regression evidence.
All extraction, runtime files and logs remain under this review directory.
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
suite = "r3"
for arg in args[:]:
    if arg.startswith("--suite="):
        suite = arg.split("=", 1)[1]
        args.remove(arg)
assert suite in {"r1", "r2", "r3", "repairs"}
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
source = HERE / "cases" if suite == "r3" else HERE.parent / ("_review_wlearn" + suite) / "cases"
if suite == "repairs":
    source = HERE / "cases"
for case in source.glob("*.py"):
    shutil.copyfile(case, case_dir / case.name)
if suite == "repairs":
    # Keep the ordinary-mkdir temp fixtures; only select the production acceptance tests.
    selected = []
    for name in ("test_wire_learn_repair1.py", "test_wire_learn_repair2.py", "test_wire_learn_2.py"):
        shutil.copyfile(ROOT / "tests/harness" / name, case_dir / name)
        if name != "test_wire_learn_2.py":
            selected.append(str(case_dir / name))
else:
    selected = [str(case_dir)]
runtime = HERE / ("runtime_" + rev[:8]) / suite
runtime.mkdir(parents=True, exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join((str(snapshot / "src"), str(snapshot))), PYTHONDONTWRITEBYTECODE="1",
           TEMP=str(runtime), TMP=str(runtime), TMPDIR=str(runtime), G6_HOME=str(runtime / "home"),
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
