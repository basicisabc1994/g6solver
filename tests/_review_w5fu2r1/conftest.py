"""Review 1 of the lifecycle follow-up 2: a G6_HOME of its own per test (under pytest's tmp_path), the record on."""
import pytest


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_CLAUDE", "C:\\nonexistent\\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", "C:\\nonexistent\\g6-no-host.exe")
    return path
