"""Candidate: updating a critic retry overwrites the earlier attempt's notices."""
from types import SimpleNamespace

from g6.harness import completion_loop as loop, patch_report
from g6.harness.workflow import evidence


FIRST = "Investigator time limit was not enforceable at caller level 0"
SECOND = "Investigator caller timeout could not be restored at caller level 1"


def exercise(tmp_path, monkeypatch, retry_has_notice):
    monkeypatch.setattr(loop, "_clock", lambda: 100.0)
    monkeypatch.setattr(loop.repo_tests, "diff_read", lambda *a: SimpleNamespace(text="diff"))
    monkeypatch.setattr(evidence, "capture_sources", lambda *a: {})
    sends = []

    def critic(*args, **kwargs):
        where = args[4]
        sends.append(kwargs.get("told", ""))
        record = dict(verdict="defect" if len(sends) == 1 else "none", rule="rule", why="offline",
                      test="def test_rule():\n    assert False\n" if len(sends) == 1 else "", error="",
                      review_returned=True)
        if len(sends) == 1:
            where.mkdir(parents=True, exist_ok=True)
            (where / loop.critic_file(1)).write_text(record["test"], encoding="utf-8")
            record["timeout_not_enforced"] = [FIRST]
        elif retry_has_notice:
            record["timeout_not_enforced"] = [SECOND]
        return record

    monkeypatch.setattr(loop, "run_critic", critic)
    monkeypatch.setattr(loop, "run_set", lambda *a, **k: loop.ProbeRun(None, {}, {}, "fixture cannot run"))
    reviews = []
    loop.review_round(SimpleNamespace(repo=tmp_path), "rule", object(),
                      SimpleNamespace(critic="system", sources=()), tmp_path, reviews, 130.0)
    assert len(sends) == 2 and sends[1], "fixture must reach the retry"
    return reviews[0]


def test_retry_keeps_timeout_notices_from_both_attempts(tmp_path, monkeypatch):
    record = exercise(tmp_path, monkeypatch, True)
    assert record["timeout_not_enforced"] == [FIRST, SECOND], record["timeout_not_enforced"]
    for observed in (False, True):
        state = {"evidence_status": "observed_by_g6"} if observed else {}
        text = "\n".join(patch_report._review_lines({**state, "reviews": [record]}))
        assert FIRST in text and SECOND in text


def test_control_retry_without_new_notices_preserves_first_attempt(tmp_path, monkeypatch):
    record = exercise(tmp_path, monkeypatch, False)
    assert record["timeout_not_enforced"] == [FIRST]
    assert FIRST in "\n".join(patch_report._review_lines({"reviews": [record]}))
