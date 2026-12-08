"""Offline review runner; all mutable state is contained in this directory."""
from pathlib import Path
import importlib.util
import os
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))
scratch = HERE / "runtime"
scratch.mkdir(exist_ok=True)
for key in ("TEMP", "TMP", "TMPDIR", "G6_HOME"):
    os.environ[key] = str(scratch)
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
for key in ("G6_CLAUDE", "G6_CODEX"):
    os.environ[key] = str(scratch / "missing-host")
os.environ.setdefault("G6_LEAN", str(Path.home() / ".elan/toolchains/leanprover--lean4---v4.32.0/bin/lean.exe"))

import pytest

spec = importlib.util.spec_from_file_location("review3_local_plugin", HERE / "conftest.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)
targets = sys.argv[1:] or ["tests/_review_certk_p0r3/test_review.py"]
raise SystemExit(pytest.main([*targets, "-q", "-p", "no:tmpdir", "--noconftest", "--tb=short"], plugins=[plugin]))
