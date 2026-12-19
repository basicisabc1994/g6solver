"""Offline named-revision runner: python tests/_review_rescompfu3r4/run_review.py REV [--suite S] [pytest args].

Production is loaded from a git-archive snapshot of REV. Every run gets fresh
config, codex, G6 home and temp folders under runs/<n>/ beside this file.
--suite _review_<dir> runs a prior review's test_adversarial.py; --suite <name>
runs tests/research/<name>.py (or tests/<path>.py when it has a slash) from the snapshot. One test file per process,
300 s wall clock, 25 s per node.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
full = subprocess.check_output(["git", "rev-parse", "--verify", sys.argv[1] + "^{commit}"],
                               cwd=REPO, text=True).strip()
snapshot = HERE / ("snapshot-" + full[:8])
if not snapshot.exists():
    archive = HERE / (full[:8] + ".tar")
    subprocess.run(["git", "archive", "--format=tar", "-o", str(archive), full,
                    "src", "tests", "pyproject.toml"], cwd=REPO, check=True, timeout=120)
    snapshot.mkdir()
    with tarfile.open(archive) as source:
        source.extractall(snapshot, filter="data")
runs = HERE / "runs"
runs.mkdir(exist_ok=True)
number = 1
while True:
    run = runs / str(number)
    try:
        run.mkdir()
    except FileExistsError:
        number += 1
        continue
    break
for name in ("temp", "home", "codex-home", "claude-home", "fake-user"):
    (run / name).mkdir()
missing = "C:\\nonexistent\\g6-no-host.exe" if os.name == "nt" else str(run / "missing-program")
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot), str(HERE)]),
           PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
           G6_HOME=str(run / "home"), CODEX_HOME=str(run / "codex-home"),
           HOME=str(run / "fake-user"), USERPROFILE=str(run / "fake-user"),
           CLAUDE_CONFIG_DIR=str(run / "claude-home"),
           TEMP=str(run / "temp"), TMP=str(run / "temp"),
           G6_CODEX=missing, G6_CLAUDE=missing,
           FASTMCP_CHECK_FOR_UPDATES="off", FASTMCP_ENV_FILE=os.devnull,
           G6_REVIEW_TEMP=str(run / "temp"), G6_DISABLE_LLM="1")
for key in ("G6_ECHA_RESEARCH", "G6_MISSION_BRIDGE", "G6_LLM_PROVIDER", "G6_LLM_MODEL", "G6_MCP_SENSITIVE"):
    env.pop(key, None)
args = sys.argv[2:]
suite = "custom"
cut = HERE
targets = [str(HERE / "test_adversarial.py")]
if "--suite" in args:
    index = args.index("--suite")
    suite = args[index + 1]
    del args[index:index + 2]
    if suite.startswith("_review_"):
        cut = REPO / "tests" / suite
        targets = [str(cut / "test_adversarial.py")]
        env["PYTHONPATH"] += os.pathsep + str(cut)
    else:
        cut = snapshot / "tests"
        targets = [str(cut / (suite if "/" in suite else "research/" + suite + ".py"))]
        suite = suite.replace("/", "__").replace(".py", "")
command = [sys.executable, "-m", "pytest", "-p", "review_tmp", "-c", str(snapshot / "pyproject.toml"),
           "--rootdir", str(snapshot), "--confcutdir", str(cut), "-p", "no:cacheprovider",
           "--junitxml", str(run / (suite + "-junit.xml")), *targets, *args]
print(f"PRODUCTION_REV={full}\nRUN={run.name}\nSUITE={suite}\nPER_NODE_HARD_TIMEOUT=25s", flush=True)
try:
    result = subprocess.run(command, cwd=snapshot, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, timeout=300)
    output, code = result.stdout, result.returncode
except subprocess.TimeoutExpired as exc:
    output = str(exc.stdout) + "\nSUITE_HARD_TIMEOUT\n"
    code = 124
with open(run / (suite + "-output.txt"), "w", encoding="utf-8", newline="\n") as handle:
    handle.write(output)
print(output)
raise SystemExit(code)
