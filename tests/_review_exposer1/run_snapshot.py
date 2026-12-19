"""Offline review runner: python tests/_review_exposer1/run_snapshot.py REV [pytest args]."""
from pathlib import Path
import io
import os
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
rev = sys.argv[1]
sha = subprocess.check_output(["git", "rev-parse", "--verify", rev], cwd=ROOT, text=True).strip()
snapshot = HERE / ("snapshot_" + sha[:8])
snapshot.mkdir(exist_ok=True)
# Production and original test fixtures are always loaded from the named archive.
for paths in (["src", "tests", "pyproject.toml"], ["README.md", "catalog", "site", "validation", "tools"]):
    blob = subprocess.check_output(["git", "archive", sha, *paths], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(blob)) as archive:
        archive.extractall(snapshot, filter="data")
cases = snapshot / "tests" / "_review_exposer1"
cases.mkdir(exist_ok=True)
for source in [*HERE.glob("test_*.py"), HERE / "conftest.py"]:
    shutil.copy2(source, cases / source.name)
temp = snapshot / "review_tmp"
temp.mkdir(exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot)]),
           PYTHONDONTWRITEBYTECODE="1", G6_DISABLE_LLM="1", G6_HOME=str(temp / "home"),
           G6_CLAUDE=str(temp / "missing"), G6_CODEX=str(temp / "missing"),
           TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
           FASTMCP_CHECK_FOR_UPDATES="off", FASTMCP_ENV_FILE=os.devnull)
env.pop("G6_MCP_SENSITIVE", None)
cmd = [sys.executable, "-m", "pytest", "tests/_review_exposer1", "-q", "-ra", "--tb=short",
       "-p", "no:tmpdir", *sys.argv[2:]]
run = subprocess.run(cmd, cwd=snapshot, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
log = HERE / ("result_" + sha[:8] + ".txt")
log.write_text(f"revision={sha}\ncwd={snapshot}\nPYTHONPATH={env['PYTHONPATH']}\ncommand={cmd!r}\n" + run.stdout,
               encoding="utf-8")
print(run.stdout)
raise SystemExit(run.returncode)
