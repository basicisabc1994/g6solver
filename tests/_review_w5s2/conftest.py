# SPDX-License-Identifier: Apache-2.0
"""Review 2 fixtures: a G6_HOME of its own per test, the workflow record on."""
import pytest


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return path
