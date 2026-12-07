"""Review 3 fixtures: a G6_HOME of its own per test (under pytest's tmp_path), the workflow record on."""
import pathlib
import sys

import pytest

# Lead's harness note: the review's tests import their helper as a sibling module (`from r3kit import ...`), which
# the repository's importlib import mode does not resolve. This line only makes that import work; no claim changes.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return path
