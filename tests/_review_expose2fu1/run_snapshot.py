"""Offline review: python tests/_review_expose2fu1/run_snapshot.py REV [pytest args].

--focused-regressions selects unchanged prior reviews and follow-up repair tests;
--regressions also includes older broad core/certificate-dependent tests.
"""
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
temp.mkdir(parents=True, exist_ok=True)
env = dict(os.environ)
env.update(PYTHONPATH=os.pathsep.join([str(snapshot / "src"), str(snapshot), str(cases),
                                    str(snapshot / "tests/_review_exposefu2")]),
           PYTHONDONTWRITEBYTECODE="1", G6_DISABLE_LLM="1", G6_HOME=str(temp / "home"),
           CODEX_HOME=str(temp / "codex"), CLAUDE_CONFIG_DIR=str(temp / "claude"),
           G6_CLAUDE=str(temp / "missing"), G6_CODEX=str(temp / "missing"),
           TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
           FASTMCP_CHECK_FOR_UPDATES="off", FASTMCP_ENV_FILE=os.devnull)
for key in ("G6_MCP_SENSITIVE", "G6_LLM_PROVIDER", "G6_LLM_MODEL", "ABSTRACTION_MCP_STATE"):
    env.pop(key, None)
extra = sys.argv[2:]
targets = ["tests/" + HERE.name + "/" + p.name for p in sorted(HERE.glob("test_*.py"))]
if "--regressions" in extra or "--focused-regressions" in extra:
    focused = "--focused-regressions" in extra
    extra.remove("--focused-regressions" if focused else "--regressions")
    targets = ["tests/" + name for name in (
        "_review_exposer1", "_review_exposer2", "_review_exposer3", "_review_exposer4",
        "_review_exposefu1", "_review_exposefu2", "_review_exposefu3")]
    targets += ["tests/core/" + name for name in (
        "test_expose_inert.py", "test_expose_inert_repair1.py", "test_expose_inert_repair2.py",
        "test_expose_inert_repair3.py", "test_expose_inert_fu_repair1.py",
        "test_expose_inert_fu_repair2.py", "test_expose_inert_fu_repair3.py",
        "test_expose_inert_fu2_repair1.py")]
    if focused:
        targets = [p for p in targets if p not in (
            "tests/core/test_expose_inert.py", "tests/core/test_expose_inert_repair1.py",
            "tests/core/test_expose_inert_repair2.py")]
    extra += ["-k", "not retired_detector_is_not_still_advertised_in_component_contract and not test_interrupt_before_publication_returns_complete_failure and not test_direct_python_append_after_commit_cannot_reaffirm_old_trace"]
cmd = [sys.executable, "-m", "pytest", *targets, "-q", "-ra", "--tb=short",
       "-p", "no:cacheprovider", "-p", "no:tmpdir", "-p", "local_temps", *extra]
run = subprocess.run(cmd, cwd=snapshot, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
label = os.environ.get("REVIEW_RUN_LABEL", sha[:8] + ("_regressions" if "--focused-regressions" in sys.argv else ""))
(HERE / ("result_" + label + ".txt")).write_text(
    f"revision={sha}\ncwd={snapshot}\ncommand={cmd!r}\n" + run.stdout, encoding="utf-8")
print(run.stdout)
raise SystemExit(run.returncode)

