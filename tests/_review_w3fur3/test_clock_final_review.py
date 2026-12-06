"""Candidate neighbour: the fresh final-review end also crosses into a monotonic consumer.

The final review must keep its fresh reserve; this does not pass it the loop end.
"""
from types import SimpleNamespace

from g6.core import keys
from g6.core.llm import NoModel
from g6.harness import completion_loop as loop, review_evidence
from g6.mcp import review_standard
from g6.workforce import patch_checks


def exercise(tmp_path, monkeypatch, offset):
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setattr(loop, "_clock", lambda: 100.0)
    monkeypatch.setattr(patch_checks.time, "monotonic", lambda: offset + 100.0)
    monkeypatch.setattr(loop.repo_tests, "change", lambda *a: SimpleNamespace(sources=()))
    monkeypatch.setattr(review_evidence, "default_preservation_enabled", lambda: False)
    monkeypatch.setattr(loop.verification_proposer, "default_caller", NoModel)
    monkeypatch.setattr(loop.verification_proposer, "unavailable", lambda *a: "offline")
    allowances = []

    def review(*args, **kwargs):
        allowances.append(kwargs["timeout_s"])
        return {"assessment": {"outcome": "insufficient_evidence", "report": "base report", "completion": {}}}

    # LEAD NOTE 2026-12-06: 340653ba moved the function to review_standard; stand-in follows it
    monkeypatch.setattr(review_standard, "reviewed", review)
    token = loop._STOP_INVESTIGATION.set(None)
    try:
        report = loop._final_review(tmp_path, "add returns the sum", "base")
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert allowances == [loop.REVIEW_S - min(30, loop.REVIEW_S // 10)], "final review must retain its own reserve"
    return report.assessment["completion"]["old_vs_new"]


def test_final_review_converts_its_fresh_end_for_old_vs_new(tmp_path, monkeypatch):
    reading = exercise(tmp_path, monkeypatch, 10_000.0)
    assert reading["reason"] == "no changed function could be compared", reading


def test_control_final_review_with_common_clock_origin(tmp_path, monkeypatch):
    reading = exercise(tmp_path, monkeypatch, 0.0)
    assert reading["reason"] == "no changed function could be compared"
