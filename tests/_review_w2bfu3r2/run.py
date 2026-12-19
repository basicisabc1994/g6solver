"""Offline revision loader: python tests/_review_w2bfu3r2/run.py REV [pytest args].

Optional --targets PATH ... replaces the default review directory.
All generated files, including archived production and temporary files, stay here.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
revision = sys.argv[1] if len(sys.argv) > 1 else "0edd5e29"
sha = subprocess.check_output(["git", "rev-parse", revision], cwd=ROOT, text=True).strip()
work = HERE / (sha[:8] + "-" + uuid.uuid4().hex[:6])
work.mkdir()
archive = work / "source.tar"
with archive.open("wb") as out:
    subprocess.run(["git", "archive", sha, "src", "tests", "pyproject.toml", "docs"],
                   cwd=ROOT, stdout=out, check=True)
snapshot = work / "s"
snapshot.mkdir()
with tarfile.open(archive) as bundle:
    bundle.extractall(snapshot, filter="data")
archive.unlink()
(snapshot / "tests" / "__init__.py").touch()
target = snapshot / "tests" / "_review_w2bfu3r2"
target.mkdir(exist_ok=True)
for source in [*HERE.glob("test_*.py"), HERE / "conftest.py"]:
    shutil.copyfile(source, target / source.name)
shutil.copyfile(HERE / "conftest.py", target / "fixture_plugin.py")
(target / "__init__.py").touch()
temporary = work / "t"
temporary.mkdir()
env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot)]),
           PYTHONDONTWRITEBYTECODE="1", TEMP=str(temporary), TMP=str(temporary),
           G6_HOME=str(work / "home"), G6_CLAUDE=str(work / "missing"), G6_CODEX=str(work / "missing"),
           G6_LLM_PROVIDER="none", G6_DISABLE_LLM="1", G6_LOOP_CRITIC="off",
           PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
arguments = sys.argv[2:]
targets = ["tests/_review_w2bfu3r2"]
if "--targets" in arguments:
    offset = arguments.index("--targets")
    targets = arguments[offset + 1:]
    arguments = arguments[:offset]
command = [sys.executable, "-B", "-m", "pytest", *targets, "-q", "--tb=short",
           "-p", "no:tmpdir", "-p", "no:cacheprovider", "-p", "tests._review_w2bfu3r2.fixture_plugin",
           *arguments]
print("Revision:", sha, "\nSnapshot:", snapshot, flush=True)
ran = subprocess.run(command, cwd=snapshot, env=env, stdout=subprocess.PIPE,
                     stderr=subprocess.STDOUT, text=True)
print(ran.stdout)
(work / "result.txt").write_text(ran.stdout, encoding="utf-8")
raise SystemExit(ran.returncode)




