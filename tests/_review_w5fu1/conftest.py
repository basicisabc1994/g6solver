"""Review of follow-up 1 (review 4 repairs): a G6_HOME of its own per test (under pytest's tmp_path), the record on."""
import pytest


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setenv("G6_CLAUDE", str(tmp_path / "no-such-host.exe"))
    monkeypatch.setenv("G6_CODEX", str(tmp_path / "no-such-host.exe"))
    return path
