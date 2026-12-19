"""Offline named-revision runner for fu4 review 2; every generated file stays in this folder.

Usage: python tests/_review_w2bp2fu4r2/run_review.py --rev REV tests/<folder>/test_x.py [pytest args]
        [--plugin=tests._review_w2bp2fu4r1.review_fixtures (default)]

Production is loaded from a `git archive` snapshot of REV (read-only git; no commit is made).
All tests/_review_w2bp2* folders of the worktree are copied over the snapshot's copies, so the
reviewer tests can run against older revisions. Fresh CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP
and TEMP folders are made under runs/<n>/ for every process. One test file per process, 300 s.
"""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tarfile
from uuid import uuid4

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
argv = sys.argv[1:]
if "--rev" in argv:
    at = argv.index("--rev")
    rev = argv[at + 1]
    del argv[at:at + 2]
else:
    rev = os.environ.get("G6_REVIEW_REV", "HEAD")
if not argv:
    raise SystemExit("usage: run_review.py --rev REV TEST_FILE [pytest args]")
commit = subprocess.check_output(["git", "rev-parse", "--verify", rev + "^{commit}"],
                                 cwd=ROOT, text=True).strip()
snapshot = HERE / ("snapshot-" + commit[:12])
snapshot.mkdir(exist_ok=True)
if not (snapshot / "pyproject.toml").exists():
    archive = HERE / (commit[:12] + ".tar")
    with archive.open("wb") as out:
        subprocess.run(["git", "archive", commit, "src", "tests", "docs", "pyproject.toml", "README.md",
                        "AGENT_GUIDE.md"], cwd=ROOT, stdout=out, check=True)
    with tarfile.open(archive) as stream:
        stream.extractall(snapshot, filter="data")
    archive.unlink()
for source in (ROOT / "tests").glob("_review_w2bp2*"):
    if not source.is_dir():
        continue
    dest = snapshot / "tests" / source.name
    dest.mkdir(exist_ok=True)
    for path in source.glob("*.py"):
        shutil.copyfile(path, dest / path.name)
plugin = "tests._review_w2bp2fu4r1.review_fixtures"
args = []
for arg in argv:
    if arg.startswith("--plugin="):
        plugin = arg.split("=", 1)[1]
    else:
        args.append(arg)
if not any("test_" in arg for arg in args):
    raise SystemExit("Name a test file explicitly")
runs = HERE / "runs"
runs.mkdir(exist_ok=True)
runtime = runs / (commit[:8] + "-" + uuid4().hex[:8])
runtime.mkdir()
env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
           PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot)]),
           TMP=str(runtime / "tmp"), TEMP=str(runtime / "tmp"), TMPDIR=str(runtime / "tmp"),
           G6_HOME=str(runtime / "g6"), CODEX_HOME=str(runtime / "codex"),
           CLAUDE_CONFIG_DIR=str(runtime / "claude"),
           G6_CODEX=r"C:\nonexistent\g6-no-host.exe", G6_CLAUDE=r"C:\nonexistent\g6-no-host.exe",
           G6_LLM_PROVIDER="none", G6_DISABLE_LLM="1")
for key in ("G6_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR", "TMP"):
    Path(env[key]).mkdir()
bootstrap = ("import sys,types,pathlib; p=types.ModuleType('tests'); "
             "p.__path__=[str(pathlib.Path.cwd()/'tests')]; sys.modules['tests']=p; "
             "import pytest; sys.exit(pytest.main(sys.argv[1:]))")
print("REVISION", commit, flush=True)
try:
    result = subprocess.run([sys.executable, "-c", bootstrap, "--confcutdir=" + str(snapshot),
                             "--basetemp=" + str(runtime / "pytest"), "-p", "no:cacheprovider",
                             "-p", plugin, *args], cwd=snapshot, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            encoding="utf-8", errors="replace", timeout=300)
    output, status = result.stdout, result.returncode
except subprocess.TimeoutExpired as exc:
    output, status = str(exc.stdout) + "\nRUNNER TIMEOUT (300s)", 124
# Persist only sanitised diagnostics, never a workstation path or user name.
for path, label in ((snapshot, "<snapshot>"), (ROOT, "<worktree>")):
    for spelling in (str(path), path.as_posix(), str(path).replace("\\", "\\\\")):
        output = output.replace(spelling, label)
for key in ("USERPROFILE", "USERNAME"):
    if os.environ.get(key):
        output = output.replace(os.environ[key], "<local>")
log = runtime / "result.txt"
log.write_text(output, encoding="utf-8")
print(output)
print("LOG", log.relative_to(ROOT))
sys.exit(status)
