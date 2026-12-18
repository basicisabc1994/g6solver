# SPDX-License-Identifier: Apache-2.0
"""Unknown durable state must outrank incomplete enrolment or approval metadata."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import improvement as imp


def test_unregistered_workflow_cannot_hide_unreadable_improvement_history(monkeypatch):
    monkeypatch.setattr(imp, "enabled", lambda: True)
    monkeypatch.setattr(imp, "_enrolment", lambda: {"workflow": "a" * 64, "generation": 0, "registered": False})

    def unreadable(self):
        raise PermissionError("injected unreadable history")

    monkeypatch.setattr(imp._State, "rows", unreadable)
    found = imp._standing(SimpleNamespace())
    assert (found["status"], found["reason"]) == ("stopped", "unknown")
    assert found["code"] == "G6_E_IMPROVEMENT_STATE_UNREADABLE"


def test_approval_head_propagates_unreadable_recorded_versions(monkeypatch):
    from g6.metaharness.api import versions_path

    workspace = Path("held-approval-workspace")
    target = versions_path(workspace)
    read = Path.read_text

    def unreadable(path, *args, **kwargs):
        if path == target:
            raise PermissionError("injected sharing violation")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unreadable)
    chain = SimpleNamespace(reload=lambda: None, head=lambda: "a" * 64)
    harness = SimpleNamespace(workspace=workspace, _ours=lambda: [],
                              store=SimpleNamespace(_chain=chain, versions=lambda: []))
    with pytest.raises(PermissionError, match="injected sharing violation"):
        imp._approval_head(harness)


def test_approval_head_retries_a_permissive_read_that_lost_the_same_versions(monkeypatch):
    from g6.metaharness.api import versions_path

    workspace = Path("held-approval-workspace")
    target = versions_path(workspace)
    read = Path.read_text
    version = {"version": 0, "profile_digest": "b" * 64}
    readings = iter([[], [version]])

    def recorded(path, *args, **kwargs):
        if path == target:
            return '[[0, "' + "b" * 64 + '"]]'
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", recorded)
    chain = SimpleNamespace(reload=lambda: None, head=lambda: "a" * 64)
    harness = SimpleNamespace(workspace=workspace, _ours=lambda: next(readings),
                              store=SimpleNamespace(_chain=chain, versions=lambda: [version]))
    assert imp._approval_head(harness) == ([version], [version])
