"""Inspect the whole MCP response, including a previous baseline's data."""
from dataclasses import replace
import json
import pytest
from g6.algorithm_design import step
from g6.workforce import repo_tests
from .helpers import h, invoke

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


@pytest.mark.parametrize("path,private", [
    (r"\\server\share\r3-private\thing.py", "r3-private"),
    (r"\\?\D:\r3-private\thing.py", "r3-private"),
    ("D:/r3-private/thing.py", "r3-private"),
    ("~/r3-private", "r3-private"),
    ("/r3-private", "r3-private"),
], ids=["unc", "extended", "forward_drive", "home_relative", "root_file"])
def test_refusal_path_is_not_in_any_reply_field(tmp_path, monkeypatch, path, private):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", h.ALLOW)
    class Refused(h.Bench):
        unconfined = ""
        def run(self, *args, **kwargs):
            def boundary():
                raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "cannot read " + path)
            return step.ConfinedRunner._noted(self, boundary)
    monkeypatch.setattr(step, "RUNNER", Refused)
    got = invoke(tmp_path / "repo", h.STILL_BROKEN)
    assert got["warning_card"]["code"] == "G6_E_ISOLATION_UNAVAILABLE", got
    assert private not in json.dumps(got), got
    assert got["completion_state"] == "blocked-escalated"


def test_withheld_refusal_is_not_echoed_in_observation_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", h.ALLOW)
    class Refused(h.Bench):
        unconfined = ""
        def baseline(self, **kwargs):
            observed = super().baseline(**kwargs)
            return replace(observed, failed_tests=(r"D:\r3-private\tests\test_logic.py::test_double",))
        def run(self, *args, **kwargs):
            def boundary():
                raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", r"cannot read D:\r3-private\repo")
            return step.ConfinedRunner._noted(self, boundary)
    monkeypatch.setattr(step, "RUNNER", Refused)
    got = invoke(tmp_path / "repo", h.STILL_BROKEN)
    assert got["warning_card"]["code"] == "G6_E_ISOLATION_UNAVAILABLE", got
    assert "cannot read" not in json.dumps(got), got
    assert "r3-private" not in json.dumps(got), got
