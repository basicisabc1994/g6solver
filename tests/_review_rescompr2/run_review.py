"""Offline reproduction: python tests/_review_rescompr2/run_review.py REV [pytest args]."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
revision = sys.argv[1]
full = subprocess.check_output(["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=REPO, text=True).strip()
snapshot = HERE / ("snapshot-" + full[:8])
if not snapshot.exists():
    archive = HERE / (full[:8] + ".tar")
    subprocess.run(["git", "archive", "--format=tar", "-o", str(archive), full,
                    "src", "tests", "pyproject.toml"], cwd=REPO, check=True)
    snapshot.mkdir()
    with tarfile.open(archive) as source:
        source.extractall(snapshot, filter="data")
run = HERE / ("run-" + full[:8])
run.mkdir(exist_ok=True)
(run / "temp").mkdir(exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot), str(HERE)]),
           PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
           G6_HOME=str(run / "home"), TEMP=str(run / "temp"), TMP=str(run / "temp"),
           G6_CODEX=str(run / "missing-program"), G6_CLAUDE=str(run / "missing-program"),
           FASTMCP_CHECK_FOR_UPDATES="off", FASTMCP_ENV_FILE=os.devnull,
           G6_REVIEW_TEMP=str(run / "temp"))
env.pop("G6_ECHA_RESEARCH", None)
env.pop("G6_MISSION_BRIDGE", None)
args = sys.argv[2:]
if "--prior-review" in args:
    args.remove("--prior-review")
    targets = [str(snapshot / "tests/_review_rescompr1/test_adversarial.py")]
    cut = HERE
elif "--shipped" in args:
    args.remove("--shipped")
    targets = [str(snapshot / "tests/research/test_research_component.py")]
    repair = snapshot / "tests/research/test_research_component_repair1.py"
    if repair.exists():
        targets.append(str(repair))
    cut = snapshot / "tests"
else:
    targets = [str(HERE / "test_adversarial.py")]
    cut = HERE
command = [sys.executable, "-m", "pytest", "-p", "review_tmp", "-c", str(snapshot / "pyproject.toml"),
           "--rootdir", str(snapshot), "--confcutdir", str(cut),
           *targets, *args]
print(f"PRODUCTION_REV={full}\nPYTHONPATH={env['PYTHONPATH']}", flush=True)
result = subprocess.run(command, cwd=snapshot, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
output_name = "prior-output.txt" if "--prior-review" in sys.argv else "shipped-output.txt" if "--shipped" in sys.argv else "output.txt"
(run / output_name).write_text(result.stdout, encoding="utf-8")
print(result.stdout)
raise SystemExit(result.returncode)

