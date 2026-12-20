# SPDX-License-Identifier: Apache-2.0
"""Confirmation precedes repository checks and the execution grant dialog."""
from types import SimpleNamespace

from g6.mcp import mission


def test_unconfirmed_mission_refuses_before_preparing_a_grant(monkeypatch):
    monkeypatch.setattr(mission.api, "bind", lambda: SimpleNamespace(
        runtime=SimpleNamespace(confirmation_pending=lambda mid: mid == "waiting")))

    def forbidden(*args, **kwargs):
        raise AssertionError("an unconfirmed mission must not prepare an execution grant")

    monkeypatch.setattr(mission.repo_tests, "checked_repo", forbidden)
    monkeypatch.setattr(mission, "_patch_execution", forbidden)
    assert mission.submission_execution("waiting", "unread-repository") == mission.blocked_reply(mission.UNCONFIRMED)
