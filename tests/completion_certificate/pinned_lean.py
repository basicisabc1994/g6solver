"""Use only the explicitly configured review toolchain, never Lean on PATH."""
import os
import subprocess
from pathlib import Path

import pytest


def require_pinned_lean():
    program = os.environ.get("G6_LEAN")
    if not program:
        pytest.skip("G6_LEAN is absent; this test requires the pinned Lean v4.32.0")
    path = Path(program)
    if not path.is_absolute() or not path.is_file():
        pytest.skip("G6_LEAN does not name an available absolute path to pinned Lean v4.32.0")
    run = subprocess.run([program, "--version"], capture_output=True, encoding="utf-8", timeout=30)
    if run.returncode != 0 or "version 4.32.0," not in run.stdout:
        pytest.skip("the configured G6_LEAN is not the required pinned Lean v4.32.0")
    return program
