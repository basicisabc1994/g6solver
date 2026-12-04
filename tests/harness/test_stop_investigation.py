"""Stop-only evidence wiring; synthetic observations establish no confinement."""
from __future__ import annotations

import json
import pytest
from g6.harness import authority, completion_defaults as defaults, completion_loop as loop, investigator as inv
from tests.harness.test_investigator import world as _world, probe, write_round

world = _world


def test_run_digests_are_read_at_the_executor_not_from_the_model(world, monkeypatch):
    run = inv.verification_search._run_check
    def observed(*a, **kw):
        return run(*a, **kw) | {"source_before": ("b" if kw["at_base"] else "c") * 64}
    monkeypatch.setattr(inv.verification_search, "_run_check", observed)
    session = inv.ScriptedSession([write_round([probe()])])
    report = inv.investigate(world.change, {"issue": "add returns the sum of integers.", "author_family": "claude"},
        session_factory=inv.SessionFactory({"codex": lambda: session}),
        budget=inv.InvestigationBudget(max_rounds=1, max_runs=2))
    assert report.run_digests == {"symptom": {"base": "b" * 64, "patch": "c" * 64}}
    evidence = loop._investigation_evidence(report, "task")
    assert isinstance(evidence, authority.Investigation)
    assert (evidence.base_digest, evidence.patch_digest) == ("b" * 64, "c" * 64)
    assert evidence.results[0].requirement_id == "task"


def test_unbound_and_different_run_pairs_remain_notes():
    result = dict(probe=probe(), quotes_verified=False, base="failed", patch="failed",
                  receipts=dict(base="receipt-b", patch="receipt-p"), written_by="investigator", round=1)
    report = inv.InvestigationReport(results=[result])
    assert loop._investigation_evidence(report, "task") is None
    assert report.not_reached


def test_only_authority_prepared_findings_can_block():
    finding = dict(code=authority.INCOMPLETE, provenance="investigator", requirement="task",
                   reproduction=dict(probe=probe(), base="failed", patch="failed"))
    assessment = {"outcome": "defect_detected", "completion": {"defects_reproduced": {
        "stated_and_repository_checks": [finding]}}}
    assert "Reproduce: python -m pytest tests/test_symptom.py" in defaults.repair_evidence(assessment)
    assessment["outcome"] = "insufficient_evidence"
    assert defaults.repair_evidence(assessment) == ""


def test_investigated_report_is_bounded_inert_and_absent_on_ordinary_reviews():
    from g6.harness import patch_report
    assert "Investigated" not in "\n".join(patch_report._review_context({}))
    note = dict(rounds=1, runs_used=2, families=dict(investigators=["codex"]), stop_reason="run budget",
                results=[dict(probe=probe(), base="failed", patch="failed")] * 100,
                not_reached=["<script>\nwrong"] * 100)
    text = "\n".join(patch_report._investigated(note))
    assert text.count("base failed") <= 6
    assert "`<script> wrong`" in text and len(text) < 6000
    assert "python -m pytest tests/test_symptom.py" in text


@pytest.mark.parametrize("disabled", [False, True])
def test_factory_without_critic_never_enrols_a_tool_session(monkeypatch, disabled):
    from g6.core import host_models, keys
    monkeypatch.setattr(keys, "read", lambda: {})
    if disabled:
        monkeypatch.setenv("G6_DISABLE_LLM", "1")
    else:
        monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    assert not host_models.session_approved("codex")
    assert defaults.investigator_factory("openai:codex") is None


def test_factory_reuses_only_the_guarded_other_family_caller(tmp_path, monkeypatch):
    from g6.core import consent_callers as consent, keys
    from g6.core.llm import NoModel

    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    # Selection-only check; real grant/admission coverage is through on_stop in the e2e file.
    monkeypatch.setattr(defaults.cloud, "is_granted", lambda *a: True)
    caller = consent.ConsentCodex(timeout=600)
    with defaults.client_scope("anthropic:claude_code", str(tmp_path), "review this patch"):
        factory = defaults.investigator_factory("openai:codex", caller)
        family, session = factory.choose("claude")
        assert family == "codex" and session.caller is caller
        assert defaults.investigator_factory("openai:codex", NoModel()) is None


@pytest.mark.parametrize("reply,reason", [
    ({"probes": [probe(path="tests/../../escape.py") | {"source": "assert False"}]}, "path"),
    ({"probes": [probe() | {"source": "assert False"}] * (inv.MAX_PROBES + 1)}, "too many"),
    ({"probes": [probe() | {"source": "#" + "\u00e9" * inv.MAX_SOURCE_BYTES}]}, "source byte"),
    ("not JSON", "JSON"),
    ({"probes": [probe() | {"source": "pytest_plugins = ['elsewhere']\n"}]}, "plugin"),
    ({"probes": [probe(path="tests/test_existing.py") | {"source": "assert False\n"}]}, "existing"),
])
def test_completion_round_refuses_unsafe_reply_without_running(world, reply, reason):
    class Caller:
        def complete(self, system, user):
            return reply if isinstance(reply, str) else json.dumps(reply)

    report = inv.investigate(world.change, {"issue": "add returns the sum of integers.", "author_family": "claude"},
        session_factory=inv.SessionFactory({"codex": lambda: inv.CompletionSession(Caller(), "codex")}),
        budget=inv.InvestigationBudget(max_rounds=1, max_runs=2))
    assert not report.results and not world.runs
    assert report.refused and any(reason in row["reason"] for row in report.refused)


def test_completion_writes_records_without_source_and_calls_once(world):
    class Caller:
        timeout = 600
        calls = []

        def complete(self, system, user):
            self.calls.append((system, user, self.timeout))
            return json.dumps({"probes": [probe() | {"source": "def test_probe():\n    assert True\n"}]})

    caller = Caller()
    session = inv.CompletionSession(caller, "codex")
    report = inv.investigate(world.change, "add returns the sum of integers.",
        session_factory=inv.SessionFactory({"codex": lambda: session}),
        budget=inv.InvestigationBudget(max_rounds=1, max_runs=2))
    assert len(caller.calls) == 1 and 0 < caller.calls[0][2] <= 180
    assert "never run code" in caller.calls[0][0].lower()
    assert "Untrusted investigation data" in caller.calls[0][1]
    assert report.results[0]["probe"] == probe() and len(world.runs) == 2
    assert report.sources["tests/test_symptom.py"] == "def test_probe():\n    assert True\n"


@pytest.mark.parametrize("bad", [
    {"path": "../test_escape.py"}, {"path": "tests/../../test_escape.py"},
    {"path": "/tests/test_escape.py"}, {"path": "C:/tests/test_escape.py"},
    {"path": "tests\\test_escape.py"}, {"source": "x" * (inv.MAX_SOURCE_BYTES + 1)},
])
def test_bad_completion_envelope_never_writes_even_earlier_valid_records(tmp_path, bad):
    record = probe() | {"source": "def test_probe():\n    assert True\n"}

    class Caller:
        def complete(self, system, user):
            return json.dumps({"probes": [record, record | bad]})

    request = inv.RoundRequest(workspace=tmp_path, base=tmp_path / "base", patch=tmp_path / "patch",
        issue="rule", diff="", instruction="plan", round=1, seconds=10, results=[], refused=[], change_map={},
        grep=[], context_cuts={}, repo=tmp_path, data={})
    with pytest.raises(ValueError, match="path|source byte"):
        inv.CompletionSession(Caller(), "codex").run(request)
    assert list(tmp_path.iterdir()) == []


def test_reproduction_prefix_is_untrusted_and_contains_source():
    report = inv.InvestigationReport(results=[dict(probe=probe(), base="failed", patch="failed",
        receipts=dict(base="b", patch="p"))], sources={"tests/test_symptom.py": "assert False\n"})
    token = loop._STOP_INVESTIGATION.set(dict(report=report, deadline=999))
    try:
        prefix = loop._reproduction_prefix()
        assert prefix.startswith("Judge from these reproductions first")
        assert "Untrusted reproduction data" in prefix
        assert json.loads(prefix.split("\n", 2)[2].strip())["sources"]["tests/test_symptom.py"] == "assert False\n"
    finally:
        loop._STOP_INVESTIGATION.reset(token)
