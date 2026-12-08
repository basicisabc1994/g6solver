"""Avoid pytest's mode-0700 temporary directories, inaccessible under this Windows sandbox."""
from pathlib import Path
from uuid import uuid4
import socket
import subprocess
import pytest


class LocalTemps:
    def mktemp(self, basename, **kwargs):
        path = Path(__file__).resolve().parents[2] / "review_tmp" / (basename + "_" + uuid4().hex[:10])
        path.mkdir(parents=True, mode=0o777)
        return path


@pytest.fixture(scope="session")
def tmp_path_factory():
    return LocalTemps()


@pytest.fixture
def tmp_path(tmp_path_factory, request):
    return tmp_path_factory.mktemp(request.node.name.split("[")[0][:45])


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6"))
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    monkeypatch.delenv("ACTION_GATING_STORE_PATH", raising=False)
    def forbidden(*args, **kwargs):
        raise AssertionError("Review forbids real network and child processes")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    monkeypatch.setattr(subprocess.Popen, "__init__", forbidden)
