# SPDX-License-Identifier: Apache-2.0
"""The prompt hook shares the MCP premortem's pure body without importing its dialog layer."""
import builtins
from pathlib import Path


def test_the_mission_keeps_the_shared_premortem_entry_point():
    from g6.harness import premortem
    from g6.mcp import mission

    assert mission.premortem_body is premortem.premortem_body


def test_precoding_can_read_the_premortem_without_the_mission_dialog(monkeypatch):
    from g6.harness import precoding

    ordinary = builtins.__import__

    def without_mission(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "g6.mcp.mission" or (name == "g6.mcp" and "mission" in (fromlist or ())):
            raise AssertionError("the prompt's pure reading must not import the MCP mission dialog")
        return ordinary(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", without_mission)
    found = precoding.derive(Path(__file__).resolve().parents[2], "Make parse accept an empty string", ask=False)
    assert found.contract.success_criteria == []
    assert found.items == () and found.status == "unavailable"
    assert found.activity == {"result": "skipped", "reason": "no model request is made for this prompt"}
