"""Additional focused controls for prepared mutations. No host, network, or real runner is used."""
import hashlib
import time
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

from g6.core.ledger import digest
from g6.harness import completion_hook as hook, outcome_history as history, patch_report
from g6.harness import self_view, session_frame, verification_search as vs
from g6.harness import premortem_store
from g6.core import keys


def test_exact_task_store_keeps_both_tasks(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    one = premortem_store.ProposalIntent(goal="first", success_criteria=["first criterion"])
    two = premortem_store.ProposalIntent(goal="second", success_criteria=["second criterion"])
    premortem_store.save(tmp_path, "first", one)
    premortem_store.save(tmp_path, "second", two)
    assert premortem_store.load(tmp_path, "first").success_criteria == ["first criterion"]
    assert premortem_store.load(tmp_path, "second").success_criteria == ["second criterion"]


def test_record_rechecks_permission_inside_the_store_lock(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_LEARNING", "on")
    monkeypatch.setattr(session_frame, "current", lambda: SimpleNamespace(learning_allowed=lambda: True))
    monkeypatch.setattr(history, "repository_id", lambda root: "a" * 64)
    monkeypatch.setattr(history, "_admitted", lambda row, repository: True)
    monkeypatch.setattr(history, "store_path", lambda repository: tmp_path / "store")
    appended = []

    @contextmanager
    def lock(path):
        monkeypatch.setenv("G6_LEARNING", "off")
        yield

    monkeypatch.setattr(history.receipt_store, "_locked", lock)
    monkeypatch.setattr(history, "ChainLedger", lambda path: SimpleNamespace(
        entries=lambda: [], append=lambda *a: appended.append(a)))
    history._record(tmp_path, {"record": "synthetic"})
    assert appended == []


def test_prompt_summary_respects_hints_off_with_a_functioning_record(monkeypatch):
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.setattr(keys, "get", lambda name: "off")
    view = replace(self_view.SelfView(), not_observed=tuple(x for x in self_view.INVENTORIES if x != "checks"))
    monkeypatch.setattr(self_view, "self_view", lambda *a, **kw: view)
    writes = []
    frame = SimpleNamespace(_events=lambda: [], boundary=SimpleNamespace(write=lambda *a: writes.append(a)))
    monkeypatch.setattr(session_frame, "current", lambda: frame)
    assert hook._session_summary("prompt", "prompt_context") == ""
    assert writes == []


def test_learning_disclosure_renders_the_real_off_switch():
    text = "\n".join(patch_report._review_context({"completion": {"learning": {
        "note": "Learning held", "notice": history.NOTICE}}}))
    assert "G6_LEARNING=off" in text and "Learning held" in text


def test_search_observer_uses_the_actual_side_kind_and_source_digest(tmp_path, monkeypatch):
    source = "def test_kept():\n    assert True\n"
    one = vs.ProposedCheck(id="retained-one", requirement_id="R", intent="preserve",
                           file="test_kept.py", source=source, test="test_kept")
    origin = vs.Origin(label="retained", retained_check=one, retained_digest=digest(one.model_dump()))
    calls, observations = [], []

    def run(*a, **kw):
        raw = {"synthetic_run": len(calls)}
        calls.append(raw)
        return raw

    def observe(root, ids, **kw):
        return lambda raw: observations.append((kw, raw))

    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "reading", lambda raw, node: {
        "result": "passed", "verdict": "passed", "detail": "", "seconds": 0.0, "tree_digest": "a" * 64})
    monkeypatch.setattr(vs, "_guarded", lambda change, raw, found: found)
    monkeypatch.setattr(vs, "_found", lambda *a, **kw: None)
    monkeypatch.setattr(session_frame, "check_observer", observe)
    # LEAD NOTE 2026-12-04 (ruling R1-1): a retained check runs only while learning is allowed, rechecked before
    # each run; this control is about the observer's side, kind and digest, so learning is allowed here.
    monkeypatch.setattr(history, "learning_reason", lambda: "")
    vs.search(SimpleNamespace(repo=tmp_path, base_commit="b" * 40), [one], {one.id: "test_kept.py"},
              deadline=time.monotonic() + 120, artifact="a" * 64, origins={one.id: origin})
    assert len(calls) == len(observations) == 2
    # LEAD NOTE 2026-12-04: a retained check runs at the base first, then on the patch
    # (verification_search.search: retained_base = read(at_base=True) before on_patch), so the true order is
    # base, patch; the line below pairs each observation with its own run.
    assert [kw["side"] for kw, _ in observations] == ["base", "patch"]
    assert all(kw["kind"] == "retained" for kw, _ in observations)
    assert all(kw["check_sha256"] == hashlib.sha256(source.encode()).hexdigest() for kw, _ in observations)
    assert all(raw is calls[i] for i, (_, raw) in enumerate(observations))
