"""Offline, revision-pinned runner: python tests/_review_wlearnr2/run_review.py REV [pytest args]."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
prior = "--prior-review" in sys.argv
if prior:
    sys.argv.remove("--prior-review")
rev = subprocess.check_output(["git", "rev-parse", "--verify", sys.argv[1] + "^{commit}"], cwd=ROOT, text=True).strip()
snapshot = HERE / ("snapshot_" + rev[:8])
snapshot.mkdir(exist_ok=True)
archive = HERE / (rev[:8] + ".tar")
if not (snapshot / "pyproject.toml").exists():
    with archive.open("wb") as output:
        subprocess.run(["git", "archive", rev, "src", "tests", "pyproject.toml"], cwd=ROOT, stdout=output, check=True)
    with tarfile.open(archive) as source:
        source.extractall(snapshot, filter="data")
cases = snapshot / "tests" / ("_review_wlearnr1_cases" if prior else "_review_wlearnr2_cases")
cases.mkdir(exist_ok=True)
case_source = HERE.parent / "_review_wlearnr1" / "cases" if prior else HERE / "cases"
for case in case_source.glob("*.py"):
    shutil.copyfile(case, cases / case.name)
runtime = HERE / ("runtime_" + rev[:8])
runtime.mkdir(exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join((str(snapshot / "src"), str(snapshot))), PYTHONDONTWRITEBYTECODE="1",
           TEMP=str(runtime), TMP=str(runtime), TMPDIR=str(runtime), G6_HOME=str(runtime / "home"),
           G6_CLAUDE=str(runtime / "missing" / "claude"), G6_CODEX=str(runtime / "missing" / "codex"),
           G6_LLM_PROVIDER="", G6_LLM_MODEL="")
args = [sys.executable, "-m", "pytest", "--confcutdir=" + str(snapshot),
        "--basetemp=" + str(runtime / "pytest"), str(cases), "-q", "-ra", *sys.argv[2:]]
result = subprocess.run(args, cwd=snapshot, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
log = HERE / (("prior_results_" if prior else "results_") + rev[:8] + ".txt")
log.write_text("REVISION=" + rev + "\nCOMMAND=" + repr(args) + "\n" + result.stdout, encoding="utf-8")
print(result.stdout)
print("Saved:", log)
sys.exit(result.returncode)
