"""Isolation for the lane-c1 review tests: a G6_HOME inside the review folder (never the person's own), no provider
chosen by the shell, no installed host program, no ambient proxy. Mirrors the tree's own tests/conftest.py."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))   # lc1_support, under any import mode

_HOME = Path(__file__).resolve().parent.parent / "home" / f"session-{os.getpid()}"
_HOME.mkdir(parents=True, exist_ok=True)
# Set before any g6 module is imported, so module-level defaults resolve inside it.
os.environ["G6_HOME"] = str(_HOME)
os.environ.pop("G6_MCP_SENSITIVE", None)
for _setting in ("G6_LLM_PROVIDER", "G6_LLM_MODEL", "G6_DISABLE_LLM"):
    os.environ.pop(_setting, None)


@pytest.fixture(autouse=True)
def lc1_isolation(tmp_path, monkeypatch):
    home = tmp_path / "g6-home"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    for name in ("G6_LLM_PROVIDER", "G6_LLM_MODEL", "G6_DISABLE_LLM", "G6_MCP_SENSITIVE",
                 "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                 "http_proxy", "https_proxy", "all_proxy", "no_proxy", "REQUEST_METHOD"):
        monkeypatch.delenv(name, raising=False)
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, r"C:\nonexistent\g6-no-host.exe")
    yield
