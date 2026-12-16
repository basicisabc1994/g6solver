"""Ordinary temp directories, hard per-node watchdog, and external-effect gates."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import uuid

import pytest


class Factory:
    def mktemp(self, basename, numbered=True):
        folder = Path(os.environ["G6_REVIEW_TEMP"]) / (basename + "-" + uuid.uuid4().hex[:10])
        folder.mkdir(parents=True)
        return folder


@pytest.fixture(scope="session")
def tmp_path_factory():
    return Factory()


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    def expired():
        sys.stderr.write("\nHARD TIMEOUT: " + item.nodeid + "\n")
        sys.stderr.flush()
        os._exit(124)
    timer = threading.Timer(25, expired)
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()


@pytest.fixture(autouse=True)
def no_external_effects(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("review safety: process/network call attempted")
    monkeypatch.setattr(subprocess.Popen, "__init__", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket.socket, "connect_ex", forbidden)
    from g6.core import host_models, llm
    monkeypatch.setattr(host_models, "find_program", lambda *a, **k: None)
    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
