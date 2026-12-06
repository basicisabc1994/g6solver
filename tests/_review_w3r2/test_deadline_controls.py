"""Clock-controlled reproduction; no host, git mutation, or confinement override."""
from types import SimpleNamespace

from g6.harness import completion_defaults as defaults, completion_loop as loop, investigator as inv


def exercise(tmp_path, monkeypatch, *, stop):
    from g6.core import keys
    from g6.core.llm import NoModel
    from g6.mcp import review_standard
    from g6.workforce import patch_checks
    now = [0.0]
    calls = []
    monkeypatch.setattr(keys, "read", lambda: {})
    from g6.harness import verification_proposer as vp
    monkeypatch.setattr(vp, "default_caller", NoModel)
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(loop.repo_tests, "change", lambda *a: SimpleNamespace(repo=tmp_path))
    monkeypatch.setattr(loop.repo_tests, "snapshot", lambda *a: {"calc.py": "same"})
    monkeypatch.setattr(defaults, "default_critic", lambda: object())
    monkeypatch.setattr(defaults, "investigator_factory", lambda *a: object())
    monkeypatch.setattr(inv, "investigate", lambda *a, **k: inv.InvestigationReport(stop_reason="wall-clock limit"))
    # LEAD NOTE 2026-12-06: 340653ba moved the function to review_standard; stand-in follows it
    monkeypatch.setattr(review_standard, "reviewed", lambda *a, **kw: calls.append(kw) or {"assessment": {}})
    monkeypatch.setattr(patch_checks, "review_change", lambda *a, **kw: {})
    token = loop._STOP_INVESTIGATION.set({} if stop else None)
    try:
        with defaults.client_scope("anthropic:claude_code", str(tmp_path), "add integers correctly"):
            if stop:
                slot = loop._ensure_investigation(SimpleNamespace(repo=tmp_path), "add integers correctly")
                # LEAD NOTE 2026-12-04 (ruling R1-1): the investigation no longer fixes a shared Stop deadline; the
                # final review takes its own. Only this setup check changes; the timeout assertion below stands.
                assert "deadline" not in slot
            # A critic and its confined base/patch checks can consume >600s within STOP_S-REVIEW_S.
            assert loop.STOP_S - loop.REVIEW_S > 650
            now[0] = 650.0
            loop._final_review(tmp_path, "add integers correctly", "HEAD")
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    return calls[0]["timeout_s"]


def test_stop_loop_does_not_spend_final_review_reserve(tmp_path, monkeypatch):
    assert exercise(tmp_path, monkeypatch, stop=True) >= 30, "final review was reduced to one second"


def test_control_ordinary_final_review_keeps_its_budget(tmp_path, monkeypatch):
    assert exercise(tmp_path, monkeypatch, stop=False) == loop.REVIEW_S - 30
