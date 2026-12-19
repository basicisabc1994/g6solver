"""Offline, isolated review: python tests/_review_expose2fu2/run_snapshot.py REV [pytest args]."""
from pathlib import Path
from uuid import uuid4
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
temp = cases / "review_tmp" / uuid4().hex[:10]
temp.mkdir(parents=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot), str(cases),
                                    str(snapshot / "tests/_review_expose2fu1")]),
           PYTHONDONTWRITEBYTECODE="1", G6_DISABLE_LLM="1", G6_HOME=str(temp / "home"),
           CODEX_HOME=str(temp / "codex"), CLAUDE_CONFIG_DIR=str(temp / "claude"),
           G6_CLAUDE=str(temp / "missing"), G6_CODEX=str(temp / "missing"),
           TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
           FASTMCP_CHECK_FOR_UPDATES="off", FASTMCP_ENV_FILE=os.devnull)
for key in ("G6_MCP_SENSITIVE", "G6_LLM_PROVIDER", "G6_LLM_MODEL", "ABSTRACTION_MCP_STATE", "ACTION_GATING_STORE_PATH"):
    env.pop(key, None)
extra = sys.argv[2:]
targets = ["tests/" + HERE.name + "/" + p.name for p in sorted(HERE.glob("test_*.py"))]
label = sha[:8]
if "--repair-checks" in extra:
    extra.remove("--repair-checks")
    targets = ["tests/core/test_expose_inert_fu_repair2.py", "tests/core/test_expose_inert_fu2_repair2.py"]
    label += "_repair"
cmd = [sys.executable, "-m", "pytest", *targets, "-q", "-ra", "--tb=short",
       "-p", "no:cacheprovider", "-p", "no:tmpdir", "-p", "local_temps", *extra]
run = subprocess.run(cmd, cwd=snapshot, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
(HERE / ("result_" + label + ".txt")).write_text(
    f"revision={sha}\ncwd={snapshot}\ncommand={cmd!r}\n" + run.stdout, encoding="utf-8")
print(run.stdout)
raise SystemExit(run.returncode)
