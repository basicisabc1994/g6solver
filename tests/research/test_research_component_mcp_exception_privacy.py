# SPDX-License-Identifier: Apache-2.0
"""Research dispatch exceptions must obey the output privacy boundary in MCP replies."""
from __future__ import annotations

import json
from urllib.parse import quote, unquote

import pytest


@pytest.fixture
def listed(monkeypatch, tmp_path):
    from g6.core import registry
    from g6.mcp import catalogue

    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))


@pytest.mark.parametrize("path", [
    "C:/fu1-private/secret.json",
    r"C:\fu1-private\secret.json",
    r"\\server\share\fu1-private\secret.json",
    "/fu1-private/secret.json",
    "../fu1-private/secret.json",
    quote(quote("C:/fu1-private/secret.json", safe=""), safe=""),
], ids=["drive", "backslash", "UNC", "POSIX", "relative", "encoded"])
def test_dispatch_exception_is_private_in_every_mcp_field(listed, monkeypatch, path):
    from g6.mcp import invoke_reply
    from g6.research import component

    called = []

    def broken(data):
        called.append(data.op)
        raise OSError(f"dispatch failed {path}")

    monkeypatch.setitem(component._RUN, "echa_verify_ledger", broken)
    reply = invoke_reply("research", "echa_verify_ledger", json.dumps({"ledger_jsonl": "bad"}))
    assert called == ["echa_verify_ledger"]
    assert reply["ok"] is False
    assert reply["completion_state"] == "blocked-escalated"
    assert reply["warning_card"]["code"] == "G6_E_INVOKE_FAILED"

    # Check the error, every card field, and any additional mirrors such as detail.
    pending = [("reply", reply)]
    while pending:
        field, value = pending.pop()
        if isinstance(value, dict):
            pending.extend((f"{field}.{key}", child) for key, child in value.items())
            pending.extend((f"{field}.<key>", key) for key in value)
        elif isinstance(value, (list, tuple)):
            pending.extend((f"{field}[{index}]", child) for index, child in enumerate(value))
        elif isinstance(value, str):
            for _ in range(8):
                value = unquote(value)
            assert "fu1-private" not in value.casefold(), (field, value)
