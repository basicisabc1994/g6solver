"""Offline review: python tests/_review_exposefu2/run_snapshot.py REV [pytest args]."""
from pathlib import Path
import io
import os
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sha = subprocess.check_output(["git", "rev-parse", "--verify", sys.argv[1]], cwd=ROOT, text=True).strip()
snapshot = HERE / ("snapshot_" + sha[:8])
snapshot.mkdir(exist_ok=True)
blob = subprocess.check_output(["git", "archive", sha, "src", "tests", "pyproject.toml", "README.md", "catalog", "site", "validation", "tools"], cwd=ROOT)
with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
    archive.extractall(snapshot, filter="data")
cases = snapshot / "tests" / HERE.name
cases.mkdir(exist_ok=True)
for source in HERE.glob("*.py"):
    shutil.copy2(source, cases / source.name)
temp = cases / "review_tmp"
temp.mkdir(exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot), str(cases)]),
           PYTHONDONTWRITEBYTECODE="1", G6_DISABLE_LLM="1", G6_HOME=str(temp / "home"),
           CODEX_HOME=str(temp / "codex"), CLAUDE_CONFIG_DIR=str(temp / "claude"),
           G6_CLAUDE=str(temp / "missing"), G6_CODEX=str(temp / "missing"),
           TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
           FASTMCP_CHECK_FOR_UPDATES="off", FASTMCP_ENV_FILE=os.devnull)
for key in ("G6_MCP_SENSITIVE", "G6_LLM_PROVIDER", "G6_LLM_MODEL", "ABSTRACTION_MCP_STATE"):
    env.pop(key, None)
cmd = [sys.executable, "-m", "pytest", *["tests/" + HERE.name + "/" + p.name for p in sorted(HERE.glob("test_*.py"))],
       "-q", "-ra", "--tb=short", "-p", "no:cacheprovider", "-p", "no:tmpdir", "-p", "local_temps", *sys.argv[2:]]
run = subprocess.run(cmd, cwd=snapshot, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
label = os.environ.get("REVIEW_RUN_LABEL", sha[:8])
(HERE / ("result_" + label + ".txt")).write_text(
    f"revision={sha}\ncwd={snapshot}\ncommand={cmd!r}\n" + run.stdout, encoding="utf-8")
print(run.stdout)
raise SystemExit(run.returncode)
