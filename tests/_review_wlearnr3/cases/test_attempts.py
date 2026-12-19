"""Started candidates, backend refusals and accounting provenance."""
import pytest
from g6.algorithm_design import autonomous, step
from g6.workforce import repo_tests
from .helpers import h, invoke

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


def test_postlaunch_isolation_coded_exception_still_spends_attempt(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", h.ALLOW)
    started = []
    class LostAfterLaunch(h.Bench):
        unconfined = ""
        def run(self, source, **kwargs):
            def lost():
                result = super(LostAfterLaunch, self).run(source, **kwargs)
                started.append(result.candidate_digest)
                # Exception shape includes a backend: it supplies no pre-launch attestation.
                raise repo_tests.RepoRefused("G6_E_ISOLATION_UNAVAILABLE", "lost boundary after launch",
                                            isolation={"backend": "fixture", "started": True})
            return step.ConfinedRunner._noted(self, lost)
    monkeypatch.setattr(step, "RUNNER", LostAfterLaunch)
    replies = [invoke(tmp_path / "repo", h.STILL_BROKEN, max_attempts=1) for _ in range(3)]
    assert len(started) == 1, ("three actual starts escaped a one-attempt budget", len(started), replies)
    assert replies[0]["result"]["stop"]["attempts_used"] == 1, ("started source was refunded", replies)


def test_ordinary_postlaunch_exception_spends_attempt(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_MCP_SENSITIVE", h.ALLOW)
    class Lost(h.Bench):
        def run(self, source, **kwargs):
            super().run(source, **kwargs)
            raise ValueError("result lost after launch")
    monkeypatch.setattr(step, "RUNNER", Lost)
    got = invoke(tmp_path / "repo", h.STILL_BROKEN, max_attempts=1)
    assert got["result"]["stop"]["attempts_used"] == 1
    assert invoke(tmp_path / "repo", h.FIXED, max_attempts=1)["warning_card"]["code"] == "G6_E_ALGO_REPAIR_LIMIT"
