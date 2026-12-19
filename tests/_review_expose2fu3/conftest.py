"""All review state stays inside this suite; no network or host models."""
from pathlib import Path
from uuid import uuid4
import socket
import pytest

class LocalTemps:
    def mktemp(self, basename, **kwargs):
        path = Path(__file__).resolve().parent / "review_tmp" / (basename + "_" + uuid4().hex[:10])
        path.mkdir(parents=True)
        return path

@pytest.fixture(scope="session")
def tmp_path_factory():
    return LocalTemps()

@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name.split("[")[0][:35])

@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.delenv("ACTION_GATING_STORE_PATH", raising=False)
    monkeypatch.delenv("ABSTRACTION_MCP_STATE", raising=False)
    def forbidden(*args, **kwargs):
        raise AssertionError("Review forbids network")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
