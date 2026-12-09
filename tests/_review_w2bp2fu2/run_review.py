"""Offline, revision-bound runner. Usage: python .../run_review.py REV [pytest args]."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
commit = subprocess.check_output(
    ["git", "rev-parse", "--verify", sys.argv[1] + "^{commit}"], cwd=ROOT, text=True
).strip()
snapshot = HERE / ("snapshot-" + commit[:12])
snapshot.mkdir(exist_ok=True)
archive = HERE / (commit[:12] + ".tar")
if not (snapshot / "pyproject.toml").exists():
    with archive.open("wb") as out:
        subprocess.run(["git", "archive", commit, "src", "tests", "docs", "pyproject.toml"],
                       cwd=ROOT, stdout=out, check=True)
    with tarfile.open(archive) as stream:
        stream.extractall(snapshot, filter="data")
for name in ("README.md", "AGENT_GUIDE.md"):
    if not (snapshot / name).exists():
        (snapshot / name).write_bytes(subprocess.check_output(["git", "show", commit + ":" + name], cwd=ROOT))
destination = snapshot / "tests" / HERE.name
destination.mkdir(exist_ok=True)
for path in [*HERE.glob("test_*.py"), HERE / "conftest.py", HERE / "review_fixtures.py"]:
    shutil.copyfile(path, destination / path.name)
temp = HERE / ("runtime-" + commit[:8] + "-" + uuid4().hex[:8])
temp.mkdir()
env = dict(os.environ, PYTHONUTF8="1", PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot)]),
           PYTHONDONTWRITEBYTECODE="1", TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp),
           G6_HOME=str(temp / "g6"), CODEX_HOME=str(temp / "codex"),
           CLAUDE_CONFIG_DIR=str(temp / "claude"),
           G6_CODEX=str(temp / "missing" / "codex"), G6_CLAUDE=str(temp / "missing" / "claude"),
           G6_LLM_PROVIDER="none", G6_DISABLE_LLM="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
for name in ("G6_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR"):
    Path(env[name]).mkdir()
bootstrap = ("import sys,types,pathlib; p=types.ModuleType('tests'); "
             "p.__path__=[str(pathlib.Path.cwd()/'tests')]; sys.modules['tests']=p; "
             "import pytest; sys.exit(pytest.main(sys.argv[1:]))")
args = sys.argv[2:] or [*("tests/" + HERE.name + "/" + path.name
                         for path in sorted(HERE.glob("test_*.py"))), "-q", "--tb=short"]
print("REVISION", commit, "SNAPSHOT", snapshot, flush=True)
result = subprocess.run([sys.executable, "-c", bootstrap, "--confcutdir=" + str(snapshot),
                         "--basetemp=" + str(temp / "pytest"), "-p", "tests._review_w2bp2fu2.review_fixtures", "-p", "pytest_timeout", "--timeout=30", "--timeout-method=thread", *args], cwd=snapshot, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", timeout=600)
log = HERE / ("result-" + commit[:12] + "-" + temp.name + ".txt")
log.write_text(result.stdout, encoding="utf-8")
print(result.stdout)
print("LOG", log)
sys.exit(result.returncode)

