"""Review-3 class controls; all inputs and critic responses are local stand-ins."""
from types import SimpleNamespace

import pytest

from g6.harness import completion_loop as loop, investigator as inv, patch_report


@pytest.mark.parametrize("cost", [0.0, 2.0, 40.0])
def test_shared_end_conversion_charges_clock_sampling(monkeypatch, cost):
    now = [100.0]
    monkeypatch.setattr(loop.time, "monotonic", lambda: 10_000 + now[0])

    def clock():
        now[0] += cost
        return now[0]

    monkeypatch.setattr(loop, "_clock", clock)
    end = loop._monotonic_end(130.0)
    assert end == 10_130 - cost
    assert end <= 10_130
    if cost == 40:
        assert end < 10_000 + now[0]


@pytest.mark.parametrize("retry_notices", [[], ["restore failed"], ["timeout unavailable", "restore failed"]])
def test_retry_attributes_every_notice_to_its_attempt(tmp_path, monkeypatch, retry_notices):
    from g6.harness.workflow import evidence

    monkeypatch.setattr(loop, "_clock", lambda: 100.0)
    monkeypatch.setattr(loop.repo_tests, "diff_read", lambda *a: SimpleNamespace(text="diff"))
    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    attempts = []

    def critic(*args, **kwargs):
        attempts.append(kwargs)
        first = len(attempts) == 1
        record = dict(verdict="defect" if first else "none", rule="rule", why="offline", test="", error="")
        if first:
            args[4].mkdir(parents=True, exist_ok=True)
            (args[4] / loop.critic_file(1)).write_text("def test_rule():\n    assert False\n", encoding="utf-8")
        notices = ["timeout unavailable"] if first else retry_notices
        if notices:
            record["timeout_not_enforced"] = notices
        return record

    monkeypatch.setattr(loop, "run_critic", critic)
    monkeypatch.setattr(loop, "run_set", lambda *a, **k: loop.ProbeRun(None, {}, {}, "offline"))
    reviews = []
    loop.review_round(SimpleNamespace(repo=tmp_path), "rule", object(),
                      SimpleNamespace(critic="system", sources=()), tmp_path, reviews, 130)
    assert len(attempts) == 2
    assert reviews[0]["timeout_not_enforced"] == ["timeout unavailable", *retry_notices]
    assert reviews[0]["timeout_notice_attempts"] == [
        {"attempt": 1, "notice": "timeout unavailable"},
        *({"attempt": 2, "notice": notice} for notice in retry_notices)]


@pytest.mark.parametrize("quote", ["'", "\u2018", "\u2019", "\u201a", "\u201b"])
def test_powershell_quotes_every_single_quote_delimiter(monkeypatch, quote):
    import os

    monkeypatch.setattr(os, "name", "nt")
    path = f"tests/it{quote}s/test_rule.py"
    assert patch_report._pytest_argument(path) == f"'tests/it{quote}{quote}s/test_rule.py'"


@pytest.mark.parametrize("limit", [64, 300, inv.MAX_REASON_CHARS])
def test_bounded_feedback_scrubs_before_cut(limit):
    value = "x" * (limit - 10) + "ghp_" + "a" * 24 + "/tail"
    # LEAD NOTE 2026-12-05 (ruling T4): the reference is the shared masker the product uses (completion_loop._seen),
    # not redact.scrub, which does not recognise this token shape and so would expect the fragment to survive.
    shown = inv._bounded_text(value, limit)
    assert shown == loop._seen(value).masked()[:limit] and "ghp_" not in shown


@pytest.mark.parametrize("field,limit", [("id", 64), ("path", 300), ("reason", inv.MAX_REASON_CHARS)])
def test_refusal_scrubs_each_whole_field_before_cut(field, limit):
    value = "x" * (limit - 10) + "ghp_" + "a" * 24 + "/tail"
    report = inv.InvestigationReport()
    inv._refuse(report, 1, value if field == "reason" else "refused", {field: value})
    # LEAD NOTE 2026-12-05 (ruling T4): the reference is the shared masker the product uses (completion_loop._seen),
    # not redact.scrub, which does not recognise this token shape and so would expect the fragment to survive.
    shown = report.refused[0][field]
    if field in ("id", "path"):
        # LEAD NOTE 2026-12-05 (merge of w3fu into rc-0.4.0): the owner's 12-02 fail-closed ruling for investigator
        # path fields wins. Masked text followed by a separator may hide a rooted path, so the whole field is withheld.
        assert shown == "[LOCAL PATH]"
        return
    assert shown == loop._seen(value).masked()[:limit] and "ghp_" not in shown
