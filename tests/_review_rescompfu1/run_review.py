"""Offline review: python tests/_review_rescompfu1/run_review.py REV [pytest args]."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
full = subprocess.check_output(
    ["git", "rev-parse", "--verify", sys.argv[1] + "^{commit}"], cwd=REPO, text=True
).strip()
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
           G6_HOME=str(run / "home"), CODEX_HOME=str(run / "codex-home"),
           HOME=str(run / "fake-user"), USERPROFILE=str(run / "fake-user"),
           CLAUDE_CONFIG_DIR=str(run / "claude-home"),
           TEMP=str(run / "temp"), TMP=str(run / "temp"),
           G6_CODEX=str(run / "missing-program"), G6_CLAUDE=str(run / "missing-program"),
           FASTMCP_CHECK_FOR_UPDATES="off", FASTMCP_ENV_FILE=os.devnull,
           G6_REVIEW_TEMP=str(run / "temp"))
for key in ("G6_ECHA_RESEARCH", "G6_MISSION_BRIDGE", "G6_LLM_PROVIDER", "G6_LLM_MODEL"):
    env.pop(key, None)
args = sys.argv[2:]
suite = "custom"
cut = HERE
if any(flag in args for flag in ("--prior1", "--prior2", "--prior3", "--prior4")):
    flag = next(flag for flag in ("--prior1", "--prior2", "--prior3", "--prior4") if flag in args)
    args.remove(flag)
    suite = flag[2:]
    targets = [str(REPO / f"tests/_review_rescompr{suite[-1]}/test_adversarial.py")]
    cut = REPO / f"tests/_review_rescompr{suite[-1]}"
elif "--fu-repair1" in args:
    args.remove("--fu-repair1")
    suite = "fu-repair1"
    targets = [str(snapshot / "tests/research/test_research_component_fu_repair1.py")]
    cut = snapshot / "tests"
elif "--repair3" in args:
    args.remove("--repair3")
    suite = "repair3"
    targets = [str(snapshot / "tests/research/test_research_component_repair3.py")]
    cut = snapshot / "tests"
elif "--shipped" in args:
    args.remove("--shipped")
    suite = "shipped"
    targets = [str(snapshot / "tests/research/test_research_component.py")]
    for n in (1, 2, 3):
        repair = snapshot / f"tests/research/test_research_component_repair{n}.py"
        if repair.exists():
            targets.append(str(repair))
    cut = snapshot / "tests"
else:
    targets = [str(HERE / "test_adversarial.py")]
command = [sys.executable, "-m", "pytest", "-p", "review_tmp", "-c", str(snapshot / "pyproject.toml"),
           "--rootdir", str(snapshot), "--confcutdir", str(cut), "-p", "no:cacheprovider",
           "--junitxml", str(run / (suite + "-junit.xml")),
           *targets, *args]
print(f"PRODUCTION_REV={full}\nPYTHONPATH={env['PYTHONPATH']}", flush=True)
result = subprocess.run(command, cwd=snapshot, env=env, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True)
(run / (suite + "-output.txt")).write_text(result.stdout, encoding="utf-8")
print(result.stdout)
raise SystemExit(result.returncode)
