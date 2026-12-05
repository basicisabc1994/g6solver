# SPDX-License-Identifier: Apache-2.0
"""Each revs17a review test gets a G6_HOME of its own; the workflow record's switch is set by each test."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))      # revs17a_kit, beside the tests


@pytest.fixture
def home(tmp_path, monkeypatch):
    # ADAPTED: bind synthetic repository folders without creating or committing git repositories.
    from g6.workforce import repo_tests
    monkeypatch.setattr(repo_tests, "checked_repo", lambda path: Path(path).resolve())
    path = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.delenv("G6_WORKFLOW_RECORD", raising=False)
    monkeypatch.delenv("G6_WORKFLOW_VIEW", raising=False)
    monkeypatch.delenv("G6_FEEDBACK_QUESTION", raising=False)
    return path


@pytest.fixture
def on(home, monkeypatch):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return home
