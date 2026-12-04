"""Offline safety controls and explicit single-file mutation loader."""
import importlib
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from g6.core import consent_callers as consent, keys
from g6.harness import authority, completion_defaults as defaults, completion_loop as loop, investigator as inv, patch_report


@pytest.fixture(autouse=True)
def empty_synthetic_settings(monkeypatch):
    monkeypatch.setattr(keys, "read", lambda: {})

# Execute only a reviewer-created source COPY when the mutation runner explicitly selects it.
if os.environ.get("G6_REVIEW_MUTANT"):
    module_name, path = os.environ["G6_REVIEW_MUTANT"].split("|", 1)
    module = importlib.import_module(module_name)
    exec(compile(Path(path).read_text(encoding="utf-8"), path, "exec"), vars(module))


def probe(**kw):
    return dict(id="rule", kind="symptom", path="tests/test_rule.py", quotes=["add returns the sum"],
                target="calc:add", rationale="Check rule", **kw)


def request(tmp_path):
    return inv.RoundRequest(workspace=tmp_path, base=tmp_path / "base", patch=tmp_path / "patch",
        issue="add returns the sum", diff="", instruction="plan", round=1, seconds=10, results=[], refused=[],
        change_map={}, grep=[], context_cuts={}, repo=tmp_path, data={})


@pytest.mark.parametrize("case", ["traversal", "absolute", "config", "backslash", "size", "count", "utf8", "existing"])
def test_envelope_rejects_without_writes(tmp_path, case):
    record = probe() | {"source": "def test_rule():\n    assert True\n"}
    records = [record]
    if case in ("traversal", "absolute", "config", "backslash"):
        record["path"] = {"traversal": "tests/../../test_bad.py", "absolute": "C:/tests/test_bad.py",
                          "config": "tests/conftest.py", "backslash": "tests\\test_bad.py"}[case]
    elif case == "size": record["source"] = "#" * (inv.MAX_SOURCE_BYTES + 1)
    elif case == "count": records = [record] * (inv.MAX_PROBES + 1)
    elif case == "utf8": record["source"] = "\ud800"
    elif case == "existing":
        (tmp_path / "tests").mkdir()
        (tmp_path / record["path"]).write_text("# original", encoding="utf-8")
    before = inv._inventory(tmp_path, time.monotonic() + 30)
    class Caller:
        timeout = 600
        def complete(self, *a): return json.dumps({"probes": records})
    with pytest.raises(ValueError): inv.CompletionSession(Caller(), "codex").run(request(tmp_path))
    assert inv._inventory(tmp_path, time.monotonic() + 30) == before


def test_completion_control_and_admission_remain_separate(tmp_path):
    class Caller:
        timeout = 600
        def complete(self, *a): return json.dumps({"probes": [probe() | {"source": "pytest_plugins = ['elsewhere']"}]})
    caller = Caller()
    before = inv._inventory(tmp_path, time.monotonic() + 30)
    inv.CompletionSession(caller, "codex").run(request(tmp_path))
    assert caller.timeout == 600
    report = inv.InvestigationReport()
    accepted, edited = inv._admit(tmp_path, before, inv._inventory(tmp_path, time.monotonic()+30), report, 1, set(), set())
    assert not accepted and not edited and "plugin" in report.refused[0]["reason"]
    assert "source" not in json.loads((tmp_path / "probes.json").read_text())[0]


@pytest.mark.parametrize("mode", ["allowed", "missing", "off", "disabled", "wrong"])
def test_factory_selection_is_same_provider_and_grant(tmp_path, monkeypatch, mode):
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    monkeypatch.setattr(keys, "read", lambda: {"G6_LOOP_CRITIC": "off"} if mode == "off" else {})
    monkeypatch.setattr(defaults, "_enabled", lambda: mode != "disabled")
    monkeypatch.setattr(defaults.cloud, "is_granted", lambda *a: mode != "missing")
    caller = consent.ConsentClaude() if mode == "wrong" else consent.ConsentCodex()
    with defaults.client_scope("anthropic:claude_code", str(tmp_path), "add returns the sum"):
        factory = defaults.investigator_factory("openai:codex", caller)
        assert bool(factory) == (mode == "allowed")
        if factory:
            family, session = factory.choose("claude")
            assert family == "codex" and session.caller is caller


def test_run_result_and_quote_binding():
    assert inv._RunResult("failed", "b", "b"*64).source_before == "b"*64
    assert inv._RunResult("failed", "b", "not-a-digest").source_before is None
    result = dict(probe=probe(), quotes_verified=True, base="failed", patch="failed",
        receipts=dict(base="b", patch="p"), written_by="investigator", round=1)
    report = inv.InvestigationReport(results=[result], run_digests={"rule": {"base": "b"*64, "patch": "c"*64}})
    evidence = loop._investigation_evidence(report, "task")
    assert evidence.base_digest == "b"*64 and evidence.patch_digest == "c"*64
    result["quotes_verified"] = False
    report = inv.InvestigationReport(results=[result])
    assert loop._investigation_evidence(report, "task") is None and report.not_reached


def test_only_authority_findings_supply_repair():
    assessment = {"outcome": "defect_detected", "completion": {"defects_reproduced": {
        "stated_and_repository_checks": [dict(code=authority.INCOMPLETE, provenance="investigator",
                                              reproduction=dict(probe=probe()))]}}}
    assert "python -m pytest tests/test_rule.py" in defaults.repair_evidence(assessment)
    assessment["outcome"] = "insufficient_evidence"
    assert defaults.repair_evidence(assessment) == ""


def test_report_only_with_stop_metadata():
    assert "Investigated" not in "\n".join(patch_report._review_context({}))
    text = "\n".join(patch_report._review_context({"completion": {"investigated": inv.InvestigationReport(
        stop_reason="wall-clock limit", families={"investigators": ["codex"]}).model_dump()}}))
    assert "## Investigated" in text and "wall-clock limit" in text and "cannot browse the repository" in text


def test_prefix_presence():
    report = inv.InvestigationReport(results=[dict(probe=probe(), base="failed", patch="failed")],
                                    sources={"tests/test_rule.py": "assert False"})
    token = loop._STOP_INVESTIGATION.set({"report": report})
    try:
        assert "Untrusted reproduction data" in loop._reproduction_prefix()
        assert "assert False" in loop._reproduction_prefix()
    finally:
        loop._STOP_INVESTIGATION.reset(token)


def test_receipt_limit_documents_current_wiring():
    from g6.harness import patch_review
    for doc in (authority.__doc__, patch_review.__doc__, patch_review.review_patch.__doc__):
        assert "The Stop review takes these digests from G6's executor's `source_before`." in doc
