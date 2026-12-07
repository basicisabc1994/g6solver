"""Isolation for the lane-c2 review tests: a G6_HOME per test (never the person's own), no provider chosen by the
shell, no installed host program, no ambient proxy. Mirrors tests/_review_lanec1/conftest.py."""
from __future__ import annotations

import os

import pytest

for _setting in ("G6_LLM_PROVIDER", "G6_LLM_MODEL", "G6_DISABLE_LLM", "G6_MCP_SENSITIVE"):
    os.environ.pop(_setting, None)


@pytest.fixture(autouse=True)
def lc2_isolation(tmp_path, monkeypatch):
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
