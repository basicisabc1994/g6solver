"""Ordinary worktree directories avoid pytest's Windows mode-0700 temp ACL issue."""
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import pytest
import subprocess
import socket
import os
import threading


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    def expired():
        print('\nHARD TIMEOUT (90s): ' + item.nodeid, flush=True)
        os._exit(124)
    watchdog = threading.Timer(90, expired)
    watchdog.daemon = True
    watchdog.start()
    try:
        yield
    finally:
        watchdog.cancel()

collect_ignore_glob = ["temp-*", "runtime-*", "snapshot-*"]


@pytest.fixture(autouse=True)
def offline_no_commits(monkeypatch):
    """Fail closed before a fixture can commit or launch a provider; no real network."""
    original = subprocess.Popen

    class GuardedPopen(original):
        def __init__(self, args, *a, **kw):
            words = [str(x) for x in args] if isinstance(args, (list, tuple)) else str(args).split()
            exe = Path(words[0]).stem.lower() if words else ""
            if exe == "git" and any(w in {"commit", "commit-tree", "push", "fetch", "pull", "clone"} for w in words[1:]):
                pytest.skip("Review action safety: fixture requires a prohibited git commit/network operation")
            if exe in {"codex", "claude"}:
                pytest.fail("Review action safety: provider program execution prohibited")
            super().__init__(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", GuardedPopen)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("Network prohibited"))


@pytest.fixture(scope="session")
def tmp_path_factory():
    root = Path(__file__).parent / ("temp-" + uuid4().hex)
    root.mkdir()

    def mktemp(basename, numbered=True):
        path = root / (basename + "-" + uuid4().hex)
        path.mkdir()
        return path

    return SimpleNamespace(mktemp=mktemp, getbasetemp=lambda: root)


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")


@pytest.fixture(autouse=True)
def isolated_client_homes(monkeypatch, tmp_path):
    for name in ("G6_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR"):
        path = tmp_path / name.lower()
        path.mkdir()
        monkeypatch.setenv(name, str(path))
