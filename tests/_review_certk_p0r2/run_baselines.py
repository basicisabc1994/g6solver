"""Rerun existing offline oracles while containing their generated files here."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))
scratch = HERE / "baseline_runtime"
scratch.mkdir(exist_ok=True)
for key in ("TEMP", "TMP", "TMPDIR"):
    os.environ[key] = str(scratch)
for key in ("G6_CLAUDE", "G6_CODEX"):
    os.environ[key] = str(scratch / "missing-host")
os.environ["G6_LEAN"] = str(Path.home() / ".elan/toolchains/leanprover--lean4---v4.32.0/bin/lean.exe")

import pytest
from g6.lean.lean_output import parse_messages

spec = importlib.util.spec_from_file_location("review2_local_temp_plugin", HERE / "conftest.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)


def safe_run_lean(lean, filename, source):
    target = HERE / "review1_replay"
    path = target / filename
    path.write_bytes(source.encode("utf-8"))
    result = subprocess.run([lean, "--json", filename], cwd=target,
                            capture_output=True, encoding="utf-8", timeout=60)
    messages, other = parse_messages(result.stdout)
    assert not other, result.stdout
    # Relative invocation also keeps the original review's raw Lean transcript
    # free from the machine's absolute workspace path.
    (target / (filename + ".jsonl")).write_bytes(result.stdout.encode("utf-8"))
    return result, messages


def relocate_review1_outputs(session, config, items):
    for item in items:
        module = item.module
        if Path(module.__file__).parent.name == "_review_certk_p0":
            target = HERE / "review1_replay"
            target.mkdir(exist_ok=True)
            module.HERE = target
            module.run_lean = safe_run_lean


plugin.pytest_collection_modifyitems = relocate_review1_outputs
raise SystemExit(pytest.main([
    "tests/completion_certificate/test_golden.py", "tests/_review_certk_p0/test_review.py",
    "-q", "-p", "no:tmpdir", "--tb=short",
], plugins=[plugin]))
