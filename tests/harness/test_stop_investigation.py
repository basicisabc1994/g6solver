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


@pytest.mark.parametrize("elapsed", [0, 650])
def test_final_review_has_its_own_reserve_after_investigation(tmp_path, monkeypatch, elapsed):
    from types import SimpleNamespace
    from g6.core import keys
    from g6.core.llm import NoModel
    from g6.harness import verification_proposer
    from g6.mcp import review_standard
    from g6.workforce import patch_checks

    now, calls, deadlines = [100.0], [], []
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    # LEAD NOTE 2026-12-05 (ruling T1 of follow-up review 3): this fake clock stands for both the loop clock and
    # time.monotonic, as in production where completion_loop._clock IS time.monotonic, so the conversion is the
    # identity here; tests/_review_w3fur3/test_clock_*.py cover the conversion between different origins.
    monkeypatch.setattr(loop, "_monotonic_end", lambda end: end)
    monkeypatch.setattr(loop.repo_tests, "snapshot", lambda *a: {"calc.py": "same"})
    monkeypatch.setattr(loop.repo_tests, "change", lambda *a: SimpleNamespace(repo=tmp_path))
    monkeypatch.setattr(defaults, "default_critic", lambda: object())
    monkeypatch.setattr(defaults, "investigator_factory", lambda *a: object())
    monkeypatch.setattr(verification_proposer, "default_caller", NoModel)
    monkeypatch.setattr(review_standard, "reviewed", lambda *a, **kw: calls.append(kw) or {
        "assessment": {"report": "offline review"}})
    monkeypatch.setattr(patch_checks, "review_change", lambda *a, **kw: deadlines.append(kw["deadline"]) or {})

    def investigate(*a, **kw):
        # The final review can itself be the first caller of _ensure_investigation.
        now[0] += kw["budget"].wall_s
        return inv.InvestigationReport(stop_reason="wall-clock limit")

    monkeypatch.setattr(inv, "investigate", investigate)
    token = loop._STOP_INVESTIGATION.set({})
    try:
        with defaults.client_scope("anthropic:claude_code", str(tmp_path), "add integers correctly"):
            if elapsed:
                loop._ensure_investigation(SimpleNamespace(repo=tmp_path), "add integers correctly")
                now[0] += elapsed
            loop._final_review(tmp_path, "add integers correctly", "HEAD")
        assert calls[0]["timeout_s"] == loop.REVIEW_S - 30
        assert deadlines == [now[0] + loop.REVIEW_S]
    finally:
        loop._STOP_INVESTIGATION.reset(token)


def test_later_loop_critic_keeps_ordinary_timeout(world, tmp_path, monkeypatch):
    class Caller:
        timeout = 1500
        seen = []

        def complete(self, system, user):
            self.seen.append(self.timeout)
            return "offline malformed reply"

    caller = Caller()
    monkeypatch.setattr(loop, "_clock", lambda: 650.0)
    # Guard selection is tested separately; this checks the real critic's timeout wiring.
    monkeypatch.setattr(loop.consent, "guard", lambda value: value)
    token = loop._STOP_INVESTIGATION.set({"report": inv.InvestigationReport(), "deadline": 600.0})
    try:
        loop.run_critic(world.change, "add integers correctly", caller, "review", tmp_path / "critic",
                        patch=loop.repo_tests.diff_read(world.change), whole=True)
        assert caller.seen == [1500]
        assert caller.timeout == 1500
    finally:
        loop._STOP_INVESTIGATION.reset(token)


def test_stop_investigation_uses_only_its_own_wall_budget(world, monkeypatch):
    from g6.core import keys

    now, budgets = [1000.0], []
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    monkeypatch.setattr(inv.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(loop.repo_tests, "snapshot", lambda *a: {"calc.py": "same"})
    monkeypatch.setattr(defaults, "default_critic", lambda: object())

    def expired(request):
        assert 0 < request.seconds <= min(180.0, loop.REVIEW_S / 3)
        now[0] += request.seconds + 1

    session = inv.ScriptedSession([expired])
    factory = inv.SessionFactory({"codex": lambda: session})
    monkeypatch.setattr(defaults, "investigator_factory", lambda *a: factory)
    real = inv.investigate

    def investigate(*a, **kw):
        budgets.append(kw["budget"])
        return real(*a, **kw)

    monkeypatch.setattr(inv, "investigate", investigate)
    token = loop._STOP_INVESTIGATION.set({"deadline": 10.0})
    try:
        with defaults.client_scope("anthropic:claude_code", str(world.change.repo), "add integers correctly"):
            slot = loop._ensure_investigation(world.change, "add integers correctly")
        assert len(session.requests) == 1  # An unrelated stale deadline must not stop this investigation.
        assert budgets[0].deadline is None
        assert 0 < budgets[0].wall_s <= loop.REVIEW_S / 3
        assert slot["report"].stop_reason == "wall-clock limit"
        assert not world.runs
    finally:
        loop._STOP_INVESTIGATION.reset(token)


def _prefix_record(report, *, masked=False):
    token = loop._STOP_INVESTIGATION.set({"report": report})
    try:
        prefix = loop._reproduction_prefix(masked=masked)
        return prefix, json.loads(prefix.split("\n", 2)[2].strip())
    finally:
        loop._STOP_INVESTIGATION.reset(token)


@pytest.mark.parametrize("masked", [False, True])
@pytest.mark.parametrize("field", ["path", "id"])
def test_masked_identifiers_omit_whole_results_in_prefix_and_report(monkeypatch, masked, field):
    from g6.core import keys
    from g6.harness import patch_report

    monkeypatch.setattr(keys, "read", lambda: {})
    unsafe = dict(probe=probe(), base="failed", patch="passed", receipts=dict(base="b", patch="p"))
    unsafe["probe"][field] = ("tests/password = 'abcd'/test_rule.py" if field == "path" else
                              "ghp_" + "a" * 24)  # This id also satisfies the admitted id pattern.
    safe = dict(probe=probe("safe"), base="passed", patch="failed", receipts=dict(base="b", patch="p"))
    report = inv.InvestigationReport(results=[unsafe, safe] + [unsafe] * 6,
        sources={unsafe["probe"]["path"]: "unsafe source", safe["probe"]["path"]: "safe source"},
        run_digests={unsafe["probe"]["id"]: dict(base="b", patch="p")})
    original = report.model_dump(mode="json")
    prefix, data = _prefix_record(report, masked=masked)
    assert data["results"] == [safe]
    assert data["sources"] == {safe["probe"]["path"]: "safe source"}
    assert data["results_dropped"] == 7
    assert data["results_dropped_reasons"] == {"probe identifier would change under masking": 7}
    text = "\n".join(patch_report._investigated(report.model_dump(mode="json")))
    assert "7 results omitted: probe identifier would change under masking" in text
    assert "python -m pytest tests/test_safe.py" in text
    for shown in (prefix, text):
        assert unsafe["probe"][field] not in shown
        assert "abcd" not in shown and "a" * 24 not in shown
    assert report.model_dump(mode="json") == original


def test_unsafe_only_report_does_not_offer_detached_source_or_command(monkeypatch):
    from g6.core import keys
    from g6.harness import patch_report

    monkeypatch.setattr(keys, "read", lambda: {})
    report = inv.InvestigationReport(results=[dict(probe=probe(path="tests/password='abcd'/test_rule.py"),
        base="failed", patch="passed", receipts=dict(base="b", patch="p"))])
    _, data = _prefix_record(report, masked=True)
    text = "\n".join(patch_report._investigated(report.model_dump(mode="json")))
    assert data["results"] == [] and data["sources"] == {} and data["results_dropped"] == 1
    assert "Reproduce:" not in text and "Probe source and receipt" not in text
    assert "1 results omitted: probe identifier would change under masking" in text


@pytest.mark.parametrize("field", ["target", "rationale", "quotes", "not_reached"])
@pytest.mark.parametrize("masked", [False, True])
def test_entire_reproduction_prefix_bounds_model_strings(field, masked):
    record = dict(probe=probe(), base="failed", patch="passed", receipts=dict(base="b", patch="p"))
    report = inv.InvestigationReport(results=[record], sources={probe()["path"]: "x" * 8000})
    value = "ordinary target \u2603\n\"" * 6000
    if field == "not_reached":
        report.not_reached = [value] * 6
    else:
        report.results[0]["probe"][field] = [value] if field == "quotes" else value
    before = report.model_dump(mode="json")
    prefix, data = _prefix_record(report, masked=masked)
    assert len(prefix) <= 16_000
    assert data["results"] and "[cut]" in prefix
    shortened = (data["not_reached"][0] if field == "not_reached" else
                 data["results"][0]["probe"][field][0] if field == "quotes" else
                 data["results"][0]["probe"][field])
    assert len(shortened) <= 256 and shortened.endswith("[cut]")
    for key in ("base", "patch", "receipts"):
        assert data["results"][0][key] == record[key]
    assert data["results"][0]["probe"]["path"] == probe()["path"]
    assert report.model_dump(mode="json") == before


@pytest.mark.parametrize("field", ["receipts", "path", "quotes"])
def test_prefix_drops_whole_trailing_results_and_counts_them(field):
    first = dict(probe=probe(), base="failed", patch="passed", receipts=dict(base="b", patch="p"))
    last = dict(probe=probe("last"), base="passed", patch="failed", receipts=dict(base="b", patch="p"))
    if field == "receipts":
        last["receipts"]["base"] = "r" * 20_000
    elif field == "path":
        last["probe"]["path"] = "tests/test_" + "p" * 20_000 + ".py"
    else:
        last["probe"]["quotes"] = ["many short quotes"] * 2000
    report = inv.InvestigationReport(results=[first, last], not_reached=["note"])
    before = report.model_dump(mode="json")
    prefix, data = _prefix_record(report)
    assert len(prefix) <= 16_000
    assert data["results"] == [first]
    assert data["results_dropped"] == 1
    assert report.model_dump(mode="json") == before


def test_prefix_limit_includes_header_and_counts_initial_result_cap():
    for size in (15_500, 15_600, 15_700):
        record = dict(probe=probe(), base="failed", patch="passed", receipts=dict(base="r" * size, patch="p"))
        prefix, data = _prefix_record(inv.InvestigationReport(results=[record]))
        assert len(prefix) <= 16_000
        assert data["results"] in ([], [record])
    record["receipts"]["base"] = "b"
    _, data = _prefix_record(inv.InvestigationReport(results=[record] * 7))
    assert data["results"] == [record] * 6
    assert data["results_dropped"] == 1


@pytest.mark.parametrize("field", ["target", "rationale", "quotes", "not_reached", "source"])
def test_prefix_masks_each_model_value_without_consuming_json(monkeypatch, field):
    from g6.core import keys

    monkeypatch.setattr(keys, "read", lambda: {})
    value = "-----BEGIN " "PRIVATE KEY-----\nsynthetic payload"
    record = dict(probe=probe(), base="failed", patch="passed",
                  receipts=dict(base="password = 'abcd'", patch="p"))
    report = inv.InvestigationReport(results=[record] * 7, sources={probe()["path"]: "assert True\n"})
    if field == "source":
        report.sources[probe()["path"]] = value
    elif field == "not_reached":
        report.not_reached = [value]
    else:
        report.results[0]["probe"][field] = [value] if field == "quotes" else value
    before = report.model_dump(mode="json")
    prefix, data = _prefix_record(report, masked=True)
    assert len(prefix) <= 16_000
    assert len(data["results"]) == 6 and data["results_dropped"] == 1
    shown = (data["sources"][probe()["path"]] if field == "source" else
             data["not_reached"][0] if field == "not_reached" else
             data["results"][0]["probe"][field][0] if field == "quotes" else
             data["results"][0]["probe"][field])
    assert shown == loop._seen(value).masked() and shown != value
    assert data["results"][0]["receipts"] == record["receipts"]
    assert report.model_dump(mode="json") == before


def test_mask_expansion_is_bounded_before_serialization_and_drop_accounting(monkeypatch):
    from g6.core import keys

    monkeypatch.setattr(keys, "read", lambda: {})
    record = dict(probe=probe(), base="failed", patch="passed", receipts=dict(base="b", patch="p"))
    record["probe"]["target"] = "x" * 6500
    source = "# password = 'abcd'\n" * 350
    report = inv.InvestigationReport(results=[record], sources={probe()["path"]: source})
    prefix, data = _prefix_record(report, masked=True)
    assert len(prefix) <= 16_000 and data["results"]
    assert "abcd" not in prefix
    # Expansion of many small values must also trigger whole-result dropping after serialization.
    record["probe"]["quotes"] = ["password = 'abcd'"] * 800
    report = inv.InvestigationReport(results=[record] * 7)
    prefix, data = _prefix_record(report, masked=True)
    assert len(prefix) <= 16_000
    assert len(data["results"]) + data["results_dropped"] == 7


@pytest.mark.parametrize("masked", [False, True])
def test_escaped_notes_cannot_exceed_final_bound_after_results_are_dropped(monkeypatch, masked):
    from g6.core import keys

    monkeypatch.setattr(keys, "read", lambda: {})
    record = dict(probe=probe(), base="failed", patch="passed", receipts=dict(base="b", patch="p"))
    report = inv.InvestigationReport(results=[record] * 7, not_reached=["\U0001f9ea" * 400] * 6)
    prefix, data = _prefix_record(report, masked=masked)
    assert len(prefix) <= 16_000
    assert len(data["results"]) + data["results_dropped"] == 7
    assert len(data["not_reached"]) + data["not_reached_dropped"] == 6


def test_source_mask_expansion_is_marked_before_source_limit(monkeypatch):
    from g6.core import keys

    monkeypatch.setattr(keys, "read", lambda: {})
    source = "#" + "a" * 7978 + "\n# password = 'abcd'\n"
    assert len(source) <= 8000 < len(loop._seen(source).masked())
    record = dict(probe=probe(), base="failed", patch="passed", receipts=dict(base="b", patch="p"))
    prefix, data = _prefix_record(inv.InvestigationReport(results=[record], sources={probe()["path"]: source}),
                                  masked=True)
    shown = data["sources"][probe()["path"]]
    assert len(prefix) <= 16_000 and len(shown) <= 8000
    assert shown.endswith("[cut]") and "abcd" not in shown


@pytest.mark.parametrize("masked", [False, True])
@pytest.mark.parametrize("size", [7999, 8000, 8001, 8100])
def test_source_cut_marker_is_visible_within_whole_prefix_bound(monkeypatch, masked, size):
    from g6.core import keys

    monkeypatch.setattr(keys, "read", lambda: {})
    source = "#" + "a" * (size - 1)
    record = dict(probe=probe(), base="failed", patch="passed", receipts=dict(base="b", patch="p"))
    report = inv.InvestigationReport(results=[record], sources={probe()["path"]: source})
    before = report.model_dump(mode="json")
    prefix, data = _prefix_record(report, masked=masked)
    shown = data["sources"][probe()["path"]]
    assert len(prefix) <= 16_000 and len(shown) <= 8000
    if size > 8000:
        assert shown.endswith("[cut]") and shown != source
    else:
        assert shown == source
    assert report.model_dump(mode="json") == before


@pytest.mark.parametrize("elapsed", [0.0, 180.0])
@pytest.mark.parametrize("preparation", [0.0, 25.0, 4325.0, 4490.0, 4491.0, 4500.0, 4501.0])
@pytest.mark.parametrize("preparation_stage", ["load", "snapshot"])
def test_stop_allowance_starts_at_entry_and_retains_fresh_final_review(
        tmp_path, monkeypatch, elapsed, preparation, preparation_stage):
    from types import SimpleNamespace
    from pathlib import Path
    from g6.core import keys
    from g6.core.llm import NoModel
    from g6.harness import codex_hooks, verification_proposer
    from g6.mcp import review_standard
    from g6.workforce import patch_checks

    class EndOfLoop(Exception):
        pass

    start = 100.0
    now, ends, final_calls, final_deadlines, budgets = [start], [], [], [], []
    change = SimpleNamespace(repo=tmp_path, sources=("calc.py",))
    monkeypatch.setattr(keys, "read", lambda: {})
    monkeypatch.setattr(loop, "_clock", lambda: now[0])
    # LEAD NOTE 2026-12-05 (ruling T1 of follow-up review 3): this fake clock stands for both the loop clock and
    # time.monotonic, as in production where completion_loop._clock IS time.monotonic, so the conversion is the
    # identity here; tests/_review_w3fur3/test_clock_*.py cover the conversion between different origins.
    monkeypatch.setattr(loop, "_monotonic_end", lambda end: end)

    def load(*args, **_):
        if preparation_stage == "load":
            now[0] += preparation
        return {}

    snapshots = []

    def snapshot(*args):
        if not snapshots and preparation_stage == "snapshot":
            now[0] += preparation
        snapshots.append(now[0])
        return {"calc.py": "same"}

    monkeypatch.setattr(loop, "_load", load)
    monkeypatch.setattr(loop.repo_tests, "checked_repo", lambda *args: tmp_path)
    monkeypatch.setattr(loop.repo_tests, "change", lambda *args: change)
    monkeypatch.setattr(loop.repo_tests, "snapshot", snapshot)
    monkeypatch.setattr(loop.proposer, "boundary", lambda *args: "")
    monkeypatch.setattr(loop, "_scouts_chosen", lambda: False)
    monkeypatch.setattr(loop, "scout_host", lambda: None)
    monkeypatch.setattr(loop, "harness", lambda: object())
    monkeypatch.setattr(defaults, "investigator_factory", lambda *args: object())

    def investigate(*args, **kwargs):
        assert kwargs["budget"].deadline == start + loop.STOP_S - loop.REVIEW_S
        available = start + loop.STOP_S - loop.REVIEW_S - now[0]
        assert kwargs["budget"].wall_s == min(180.0, loop.REVIEW_S / 3, available)
        budgets.append(kwargs["budget"].wall_s)
        now[0] += min(elapsed, kwargs["budget"].wall_s)
        return inv.InvestigationReport(stop_reason="wall-clock limit")

    def review_round(*args):
        ends.append(args[-1])
        now[0] = max(now[0], args[-1])  # A late preparation cannot rewind the clock.
        raise EndOfLoop

    def cegis(*args, **kwargs):
        kwargs["runner"].check()
        pytest.fail("review round was not reached")

    monkeypatch.setattr(inv, "investigate", investigate)
    monkeypatch.setattr(loop, "review_round", review_round)
    monkeypatch.setattr(loop, "cegis", cegis)
    monkeypatch.setattr(verification_proposer, "default_caller", NoModel)
    monkeypatch.setattr(review_standard, "reviewed", lambda *args, **kwargs:
                        final_calls.append(kwargs) or {"assessment": {"report": "offline review"}})
    monkeypatch.setattr(patch_checks, "review_change", lambda *args, **kwargs:
                        final_deadlines.append(kwargs["deadline"]) or {})
    token = loop._STOP_INVESTIGATION.set({})
    try:
        with defaults.client_scope("openai:codex", str(tmp_path), "add returns the sum"):
            with pytest.raises(EndOfLoop):
                loop._advance_inner(tmp_path, "add returns the sum", "HEAD", tmp_path / "session",
                                    None, object(), "", True, "")
            slot = loop._STOP_INVESTIGATION.get()
            if preparation > loop.STOP_S - loop.REVIEW_S - 10:
                assert not budgets
                assert slot["report"].stop_reason == "Investigator did not run: no time left in this Stop review"
                assert slot["report"].not_reached == ["no time left in this Stop review"]
                assert slot["evidence"] is None
                assert slot["report"].stop_reason in "\n".join(loop.patch_report._investigated(
                    slot["report"].model_dump(mode="json")))
            else:
                assert len(budgets) == 1
            loop._final_review(tmp_path, "add returns the sum", "HEAD")
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    assert ends == [start + loop.STOP_S - loop.REVIEW_S]
    assert final_calls[0]["timeout_s"] == loop.REVIEW_S - 30
    assert final_deadlines == [start + max(loop.STOP_S, preparation + loop.REVIEW_S)]
    codex_timeout = codex_hooks.configuration()["hooks"]["Stop"][0]["hooks"][0]["timeout"]
    hooks_path = Path(__file__).resolve().parents[2] / "plugins/g6/hooks/hooks.json"
    claude_hooks = json.loads(hooks_path.read_text(encoding="utf-8"))["hooks"]["Stop"]
    claude_timeouts = [hook["timeout"] for group in claude_hooks for hook in group["hooks"]]
    assert final_deadlines[0] - start <= min(codex_timeout, *claude_timeouts)
