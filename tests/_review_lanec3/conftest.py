"""Isolation for the lane-c3 review tests: a G6_HOME per test (never the person's own), no provider chosen by the
shell, no installed host program, no ambient proxy, no network. Mirrors tests/_review_lanec2/conftest.py."""
from __future__ import annotations

import os
import socket

import pytest

for _setting in ("G6_LLM_PROVIDER", "G6_LLM_MODEL", "G6_DISABLE_LLM", "G6_MCP_SENSITIVE"):
    os.environ.pop(_setting, None)


@pytest.fixture(autouse=True)
def lc3_isolation(tmp_path, monkeypatch):
    home = tmp_path / "g6-home"
    home.mkdir()
    monkeypatch.setenv("G6_HOME", str(home))
    for name in ("G6_LLM_PROVIDER", "G6_LLM_MODEL", "G6_DISABLE_LLM", "G6_MCP_SENSITIVE",
                 "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
                 "http_proxy", "https_proxy", "all_proxy", "no_proxy", "REQUEST_METHOD"):
        monkeypatch.delenv(name, raising=False)
    for name in ("G6_CLAUDE", "G6_CODEX"):
        monkeypatch.setenv(name, r"C:\nonexistent\g6-no-host.exe")
    connect = socket.socket.connect

    def local_only(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) and address else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise ConnectionRefusedError(f"the lane-c3 review tests reach no network service: {address!r}")
        return connect(self, address, *args, **kwargs)

    def refuse(*args, **kwargs):
        raise ConnectionRefusedError("the lane-c3 review tests reach no network service")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", local_only)
    yield
