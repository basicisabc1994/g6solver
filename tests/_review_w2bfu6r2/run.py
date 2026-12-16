"""Offline revision loader: python -B tests/_review_w2bfu6r2/run.py REV [test_file.py | tests/x/y.py[::node] ...] [-- pytest args].

Archives REV's src/tests/docs/pyproject.toml into a scratch folder, copies this review's
tests in, and runs ONE test file per pytest process (300 s wall-clock limit each).
Scratch root: environment variable RVF6R2_SCRATCH, else <this folder>/_runs.
Every run gets its own CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP, TEMP and --basetemp.
A name containing "/" is a repository-relative test file (or node) taken from REV's own snapshot.
A name of the form "path|expression" runs one -k partition of that file.
Optional: RVF6R2_SRC_REV=<rev> swaps in that revision's src/ (revert proof); RVF6R2_MUTATE=<json file> applies
[[file, old, new], ...] exact single-occurrence replacements to the snapshot (mutation check).
"""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tarfile
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NAME = HERE.name


def main(argv):
    revision = argv[0] if argv else "HEAD"
    rest = argv[1:]
    extra = []
    if "--" in rest:
        offset = rest.index("--")
        rest, extra = rest[:offset], rest[offset + 1:]
    files = rest or sorted(p.name for p in HERE.glob("test_*.py"))
    sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", revision], text=True).strip()
    scratch = Path(os.environ.get("RVF6R2_SCRATCH") or (HERE / "_runs"))
    work = scratch / (sha[:8] + "-" + uuid.uuid4().hex[:6])
    work.mkdir(parents=True)
    archive = work / "source.tar"
    with archive.open("wb") as out:
        subprocess.run(["git", "-C", str(ROOT), "archive", sha, "src", "tests", "pyproject.toml", "docs"],
                       stdout=out, check=True)
    snapshot = work / "s"
    snapshot.mkdir()
    with tarfile.open(archive) as bundle:
        bundle.extractall(snapshot, filter="data")
    archive.unlink()
    source_revision = os.environ.get("RVF6R2_SRC_REV")
    if source_revision:
        # Revert proof: REV's tests against another revision's production source.
        source_sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", source_revision], text=True).strip()
        shutil.rmtree(snapshot / "src")
        with archive.open("wb") as out:
            subprocess.run(["git", "-C", str(ROOT), "archive", source_sha, "src"], stdout=out, check=True)
        with tarfile.open(archive) as bundle:
            bundle.extractall(snapshot, filter="data")
        archive.unlink()
        print("Source revision:", source_sha, flush=True)
    mutation = os.environ.get("RVF6R2_MUTATE")
    if mutation:
        # Mutation check: JSON list of [snapshot-relative file, exact old text, new text]; old occurs exactly once.
        for relative, old, new in json.loads(Path(mutation).read_text(encoding="utf-8")):
            file = snapshot / relative
            text = file.read_text(encoding="utf-8")
            assert text.count(old) == 1, f"mutation anchor not unique in {relative}: {old!r}"
            file.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
            print("Mutated:", relative, flush=True)
    (snapshot / "tests" / "__init__.py").touch()
    target = snapshot / "tests" / NAME
    if target.exists():
        shutil.rmtree(target)
    target.mkdir()
    for source in [*HERE.glob("test_*.py"), HERE / "conftest.py"]:
        shutil.copyfile(source, target / source.name)
    (target / "__init__.py").touch()
    missing = os.environ.get("G6_CLAUDE") or str(work / "missing" / "g6-no-host.exe")
    status = 0
    print("Revision:", sha, "\nWork:", work, flush=True)
    for index, name in enumerate(files):
        run = work / f"run{index}"
        dirs = {key: run / key for key in ("cc", "cx", "h", "t", "bt")}
        for key in ("cc", "cx", "h", "t"):
            dirs[key].mkdir(parents=True)
        env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot)]),
                   PYTHONDONTWRITEBYTECODE="1", CLAUDE_CONFIG_DIR=str(dirs["cc"]), CODEX_HOME=str(dirs["cx"]),
                   G6_HOME=str(dirs["h"]), TEMP=str(dirs["t"]), TMP=str(dirs["t"]),
                   G6_CLAUDE=missing, G6_CODEX=missing, G6_LLM_PROVIDER="none", G6_DISABLE_LLM="1",
                   G6_LOOP_CRITIC="off", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", RVF4_SNAPSHOT=str(snapshot))
        env.pop("G6_ALLOW_UNCONFINED", None)
        selector = []
        if "|" in name:
            name, expression = name.split("|", 1)
            selector = ["-k", expression.removeprefix("-k").strip()]
        node = name if "/" in name else f"tests/{NAME}/{name}"
        command = [sys.executable, "-B", "-m", "pytest", node, "-q", "--tb=short",
                   "-p", "no:cacheprovider", f"--basetemp={dirs['bt']}", *selector, *extra]
        try:
            ran = subprocess.run(command, cwd=snapshot, env=env, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, timeout=300)
            output, code = ran.stdout, ran.returncode
        except subprocess.TimeoutExpired as exc:
            output, code = (exc.stdout or "") + "\nTIMEOUT after 300 s", 124
        label = name + (f" -k {selector[1]}" if selector else "")
        print(f"===== {label} (exit {code})\n{output}", flush=True)
        (work / f"result-{index}-{Path(name.split('::')[0]).name}.txt").write_text(output, encoding="utf-8",
                                                                                    newline="\n")
        status = status or code
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
