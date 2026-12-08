"""Offline, revision-bound runner: python tests/_review_w2bp2r1/run_review.py REV [pytest args]."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
revision = sys.argv[1]
commit = subprocess.check_output(["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=ROOT, text=True).strip()
snapshot = HERE / ("snapshot-" + commit[:12])
snapshot.mkdir(exist_ok=True)
archive = HERE / (commit[:12] + ".tar")
if not (snapshot / "pyproject.toml").exists():
    with archive.open("wb") as stream:
        subprocess.run(["git", "archive", commit, "src", "tests", "pyproject.toml"], cwd=ROOT, stdout=stream, check=True)
    with tarfile.open(archive) as stream:
        stream.extractall(snapshot, filter="data")
test_dir = snapshot / "tests" / "_review_w2bp2r1"
test_dir.mkdir(exist_ok=True)
for path in [*HERE.glob("test_*.py"), HERE / "conftest.py"]:
    shutil.copyfile(path, test_dir / path.name)
temp_root = HERE / "temp"
temp_root.mkdir(exist_ok=True)
run_temp = temp_root / (commit[:8] + "-" + uuid4().hex[:8])
run_temp.mkdir()
env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot)]),
           PYTHONDONTWRITEBYTECODE="1", TMP=str(run_temp), TEMP=str(run_temp), TMPDIR=str(run_temp),
           G6_HOME=str(run_temp / "g6-home"), G6_CODEX=str(run_temp / "missing" / "codex"),
           G6_CLAUDE=str(run_temp / "missing" / "claude"), G6_LLM_PROVIDER="none")
args = sys.argv[2:] or ["tests/_review_w2bp2r1", "-q", "--tb=short"]
bootstrap = ("import sys, types, pathlib; "
             "p=types.ModuleType('tests'); p.__path__=[str(pathlib.Path.cwd()/'tests')]; "
             "sys.modules['tests']=p; import pytest; sys.exit(pytest.main(sys.argv[1:]))")
command = [sys.executable, "-c", bootstrap, "--confcutdir=" + str(snapshot),
           "--basetemp=" + str(run_temp / "pytest"), *args]
print("REVISION", commit, "SNAPSHOT", snapshot, flush=True)
result = subprocess.run(command, cwd=snapshot, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
log = HERE / ("result-" + commit[:12] + "-" + run_temp.name + ".txt")
log.write_text(result.stdout, encoding="utf-8")
label = "consumer" if "test_consumer.py" in " ".join(args) else "helper" if "test_helper_baseline.py" in " ".join(args) else "disk"
(HERE / (label + "-" + commit[:8] + ".txt")).write_text(result.stdout, encoding="utf-8")
print(result.stdout)
sys.exit(result.returncode)
