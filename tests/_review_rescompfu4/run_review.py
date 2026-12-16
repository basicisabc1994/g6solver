"""Offline named-revision review; all generated state stays beside this file."""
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
env["G6_DISABLE_LLM"] = "1"
for key in ("G6_ECHA_RESEARCH", "G6_MISSION_BRIDGE", "G6_LLM_PROVIDER", "G6_LLM_MODEL",
            "G6_MCP_SENSITIVE"):
    env.pop(key, None)
args = sys.argv[2:]
suite = "custom"
cut = HERE
targets = [str(HERE / "test_adversarial.py")]
for name in ("prior1", "prior2", "prior3", "prior4", "priorfu1", "priorfu2", "priorfu3", "fu-repair1", "fu-repair2", "fu-repair3", "shipped"):
    flag = "--" + name
    if flag not in args:
        continue
    args.remove(flag)
    suite = name
    if name.startswith("prior"):
        directory = "_review_rescompfu" + name[-1] if name.startswith("priorfu") else "_review_rescompr" + name[-1]
        cut = REPO / "tests" / directory
        targets = [str(cut / "test_adversarial.py")]
        env["PYTHONPATH"] += os.pathsep + str(cut)
    else:
        cut = snapshot / "tests"
        if name.startswith("fu-repair"):
            targets = [str(cut / "research" / ("test_research_component_" + name.replace("-", "_") + ".py"))]
        else:
            targets = [str(cut / "research/test_research_component.py")]
            targets += [str(cut / f"research/test_research_component_repair{n}.py") for n in (1, 2, 3)]
    break
command = [sys.executable, "-m", "pytest", "-p", "review_tmp", "-c", str(snapshot / "pyproject.toml"),
           "--rootdir", str(snapshot), "--confcutdir", str(cut), "-p", "no:cacheprovider",
           "--junitxml", str(run / (suite + "-junit.xml")), *targets, *args]
print(f"PRODUCTION_REV={full}\nPYTHONPATH={env['PYTHONPATH']}", flush=True)
result = subprocess.run(command, cwd=snapshot, env=env, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True)
(run / (suite + "-output.txt")).write_text(result.stdout, encoding="utf-8")
print(result.stdout)
raise SystemExit(result.returncode)
