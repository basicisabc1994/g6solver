import pytest


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    return path
