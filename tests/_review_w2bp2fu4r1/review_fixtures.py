"""Runner plugin: hard per-test watchdog, offline guard, temp folders inside the snapshot."""
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import os
import socket
import subprocess
import threading

import pytest

HARD_SECONDS = 120


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    def expired():
        print("\nHARD TIMEOUT (%ss): %s" % (HARD_SECONDS, item.nodeid), flush=True)
        os._exit(124)
    watchdog = threading.Timer(HARD_SECONDS, expired)
    watchdog.daemon = True
    watchdog.start()
    try:
        yield
    finally:
        watchdog.cancel()


@pytest.fixture(autouse=True)
def offline_no_commits(monkeypatch):
    """Fail closed before a fixture can commit or launch a provider; no real network."""
    original = subprocess.Popen

    class GuardedPopen(original):
        def __init__(self, args, *a, **kw):
            words = [str(x) for x in args] if isinstance(args, (list, tuple)) else str(args).split()
            exe = Path(words[0]).stem.lower() if words else ""
            if exe == "git" and any(w in {"commit", "commit-tree", "push", "fetch", "pull", "clone"}
                                    for w in words[1:]):
                pytest.skip("Review action safety: fixture requires a prohibited git commit/network operation")
            if exe in {"codex", "claude"}:
                pytest.fail("Review action safety: provider program execution prohibited")
            super().__init__(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", GuardedPopen)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: pytest.fail("Network prohibited"))


@pytest.fixture(scope="session")
def tmp_path_factory():
    root = Path(os.environ["TMP"]) / ("cases-" + uuid4().hex[:8])
    root.mkdir()

    def mktemp(basename, numbered=True):
        path = root / (basename + "-" + uuid4().hex[:8])
        path.mkdir()
        return path

    return SimpleNamespace(mktemp=mktemp, getbasetemp=lambda: root)


@pytest.fixture
def tmp_path(tmp_path_factory):
    return tmp_path_factory.mktemp("case")


@pytest.fixture(autouse=True)
def isolated_client_homes(monkeypatch, tmp_path):
    for name in ("G6_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR", "TMP", "TEMP", "TMPDIR"):
        path = tmp_path / ("review-" + name.lower())
        path.mkdir()
        monkeypatch.setenv(name, str(path))
