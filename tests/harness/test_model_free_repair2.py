# SPDX-License-Identifier: Apache-2.0
"""Repair 2: publication allowance, host custody, and observational differentials."""
import ast
import inspect
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core import component_process
from g6.harness import completion_loop, model_free_probes as mf, patch_report, patch_review
from g6.harness import verification_search as vs, verification_templates as vt


def memory_probe(monkeypatch, provenance="g6_derived", threshold=10):
    base = "def f(n):\n    if n > 10:\n        return n * 2\n    return 0\n"
    patch = base.replace("n * 2", "n * 3").replace("n > 10", f"n > {threshold}")
    change = SimpleNamespace(repo=Path.cwd(), base_commit="a" * 40, files=("m.py",))
    tree = vt.Tree(Path.cwd(), change, frozenset({"m.py"}), frozenset({"m.py"}),
                   {("m.py", vt.BASE): base, ("m.py", vt.PATCH): patch})
    monkeypatch.setattr(vt.Tree, "read", classmethod(lambda cls, *a, **kw: tree))
    one = vt.TemplateInstance(id="g6-mf-r2-lane", template="differential.v1", requirement_id="g6-model-free",
        intent="preserve", provenance=provenance,
        bindings={"function": "m.f", "mode": "outputs", "calls": [{"args": [11], "kwargs": {}}]})

    def transport(*args, at_base, **kwargs):
        return {"result": "passed", "verdict": "passed", "detail": "recorded", "seconds": 0,
                "tree_digest": ("b" if at_base else "c") * 64,
                "execution_artifact": {"sha256": "d" * 64}, "output": "BASE" if at_base else "PATCH",
                "observations": [{"input": {"args": [11], "kwargs": {}}, "output": 22 if at_base else 33}]}

    monkeypatch.setattr(vs, "_run_check", transport)
    monkeypatch.setattr(vs, "reading", lambda ran, node: ran)
    monkeypatch.setattr(vs, "_guarded", lambda change, ran, found: found)
    return tree, change, mf.Derived(instances=[one], inputs={one.id: ["diff_literal"]})


@pytest.mark.parametrize("remaining", [0, 0.25, 60])
def test_report_starts_only_with_remaining_stage_window(monkeypatch, remaining):
    now = [1060 - remaining]
    monkeypatch.setattr(mf, "_clock", lambda: now[0])
    windows = []
    monkeypatch.setattr(vt, "prepare", lambda *a, **kw: vt.Prepared())

    def report(*args):
        windows.append(component_process.checkpoint())
        raise component_process.ExecutionInterrupted("local report allowance spent")

    monkeypatch.setattr(mf, "_person_report", report)
    got = mf.run(Path.cwd(), object(), mf.Derived(), config={}, deadline=1300, artifact="e" * 64,
                 before={}, started=1000, session_folder=Path.cwd())
    assert bool(windows) is bool(remaining)
    assert all(window is not None and 0 < window <= remaining for window in windows)
    assert got.not_reached and not got.search.reasons


@pytest.mark.parametrize("has_session", [False, True])
def test_missing_session_is_named_without_publication(monkeypatch, has_session):
    monkeypatch.setattr(mf, "_clock", lambda: 1000.)
    monkeypatch.setattr(vt, "prepare", lambda *a, **kw: vt.Prepared())
    reports = []
    monkeypatch.setattr(mf, "_person_report", lambda *args: reports.append(args[0]))
    folder = Path.cwd() if has_session else None
    got = mf.run(Path.cwd(), object(), mf.Derived(), config={}, deadline=1300, artifact="e" * 64,
                 before={}, started=1000, session_folder=folder)
    assert reports == ([folder] if has_session else [])
    assert (dict(check="person probe report", reason="no session folder") in got.not_reached) is (not has_session)


@pytest.mark.parametrize("elapsed", [0, 59.75])
def test_report_window_uses_allowance_remaining_after_search(monkeypatch, elapsed):
    now = [1000.]
    monkeypatch.setattr(mf, "_clock", lambda: now[0])
    monkeypatch.setattr(vt, "prepare", lambda *a, **kw: vt.Prepared())
    windows = []

    def search(*args, **kwargs):
        now[0] += elapsed
        return vs.Search()

    monkeypatch.setattr(vs, "search", search)
    monkeypatch.setattr(mf, "_person_report", lambda *args: windows.append(component_process.checkpoint()))
    mf.run(Path.cwd(), object(), mf.Derived(), config={}, deadline=1300, artifact="e" * 64,
           before={}, started=1000, session_folder=Path.cwd())
    assert len(windows) == 1 and 0 < windows[0] <= 60-elapsed


@pytest.mark.parametrize("elapsed", [0.1, 61])
def test_person_report_stops_before_save_when_rendering_exhausts_window(monkeypatch, elapsed):
    from g6.core import cloud_consent, storage

    now = [1000.]
    monkeypatch.setattr(mf, "_clock", lambda: now[0])
    monkeypatch.setattr(component_process.time, "monotonic", lambda: now[0])
    home = Path.cwd() / ".build" / "home"
    folder = home / "completion_loop" / ("1" * 32)
    monkeypatch.setattr(storage, "state_path", lambda: home)
    monkeypatch.setattr(storage, "contained", lambda home, path, **kw: path)
    monkeypatch.setattr(Path, "mkdir", lambda *a, **kw: None)
    monkeypatch.setattr(vt, "prepare", lambda *a, **kw: vt.Prepared())
    writes = []

    def render(*args):
        now[0] += elapsed
        return "held observations"

    monkeypatch.setattr(patch_report, "probe_report", render)
    monkeypatch.setattr(Path, "write_bytes", lambda *args: writes.append(args))
    monkeypatch.setattr(cloud_consent.os, "replace", lambda *args: None)
    got = mf.run(Path.cwd(), object(), mf.Derived(), config={}, deadline=1300, artifact="e" * 64,
                 before={}, started=1000, session_folder=folder)
    assert bool(writes) is (elapsed < 60)
    assert bool(got.not_reached) is (elapsed >= 60)


@pytest.mark.parametrize("enabled", [False, True])
def test_completion_host_passes_its_session_only_when_on(monkeypatch, enabled):
    monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", "on" if enabled else "off")
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    seen = []
    monkeypatch.setattr(completion_loop, "review_patch", lambda *a, **kw: seen.append(kw) or {})
    folder = Path.cwd() / "host-session"
    completion_loop._final_review(Path.cwd(), "task", "base", session=folder)
    assert bool(seen)
    assert seen[0].get("session_folder") == (folder if enabled else None)
    assert ("session_folder" in seen[0]) is enabled


@pytest.mark.parametrize("enabled", [False, True])
def test_review_entry_forwards_session_only_when_on(monkeypatch, enabled):
    monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", "on" if enabled else "off")
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    monkeypatch.setattr(patch_review.repo_tests, "checked_repo", lambda root: Path(root))
    monkeypatch.setattr(patch_review.repo_tests, "snapshot", lambda root: {})
    monkeypatch.setattr(patch_review.repo_tests, "change", lambda *args: object())
    seen = []
    monkeypatch.setattr(patch_review, "_assess", lambda *a, **kw: seen.append(kw) or {})
    folder = Path.cwd() / "host-session"
    patch_review.review_patch(Path.cwd(), task="task", requirements=[{"id": "R", "text": "task", "checks": []}],
                              session_folder=folder)
    assert len(seen) == 1
    assert seen[0].get("session_folder") == (folder if enabled else None)
    assert ("session_folder" in seen[0]) is enabled


@pytest.mark.parametrize("enabled", [False, True])
def test_review_forwards_host_session_inside_opt_in_guard(monkeypatch, enabled):
    monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", "on" if enabled else "off")
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    function = next(n for n in ast.parse(inspect.getsource(patch_review)).body
                    if isinstance(n, ast.FunctionDef) and n.name == "_assess")
    # The merged Stop-owned explicit-probe guard adds stop_change, a dependency of the stage call.
    # LEAD NOTE 2026-12-06: cc88b5f2 sizes the stage's room by the retained checks too and builds the reply,
    # which reads the stage's notes, in one statement; the seam is the stage's guard, so the reply statement is left out.
    body = [n for n in function.body if any(
        isinstance(child, ast.Name) and child.id in {"mf", "model_free_probes", "stop_change"} or
        isinstance(child, ast.alias) and child.name == "model_free_probes" for child in ast.walk(n))
        and not isinstance(n, (ast.Return, ast.Try))
        and not (isinstance(n, ast.Assign) and [t.id for t in n.targets if isinstance(t, ast.Name)] == ["reply"])]
    seen = []
    monkeypatch.setattr(mf, "stage", lambda *a, **kw: seen.append(kw) or mf.Result())
    folder = Path.cwd() / "host-session"
    namespace = dict(os=os, config={}, root=Path.cwd(), change=object(), deadline=1300,
        artifact="e" * 64, before={}, roots=(), present=[], derived=[], second=None,
        instances=[], proposed=[], retained=[], reasons=[], prepared=None, session_folder=folder)
    exec(compile(ast.Module(body=body, type_ignores=[]), "actual review seam", "exec"), namespace)
    assert bool(seen) is enabled
    if enabled:
        assert seen[0]["session_folder"] is folder


@pytest.mark.parametrize("provenance", ["stated", "g6_derived"])
def test_derived_difference_is_observational_and_still_saved(monkeypatch, provenance):
    tree, change, derived = memory_probe(monkeypatch, provenance)
    if provenance == "g6_derived":
        derived = mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT, executed=frozenset(),
                            deadline=mf._clock()+2, room=20)
    saved = []
    monkeypatch.setattr(mf, "_save", lambda *args: saved.append(args[1]))
    monkeypatch.setattr(mf, "_person_report", lambda *args: None)
    got = mf.run(tree.root, change, derived, config={}, deadline=mf._clock()+300,
                 artifact="e" * 64, before={}, session_folder=Path.cwd())
    activity, = got.search.activities
    if provenance == "stated":
        assert activity["result"] == vs.COUNTEREXAMPLE
        assert not got.search.notes and not saved
    else:
        note, = got.search.notes
        assert note["result"] == vs.BEHAVIOUR_CHANGED
        assert note["scope"] == "unknown"
        assert "declares" not in note["detail"]
        assert "scope_unknown" in [d["reason"] for d in derived.decisions if d["status"] == "applicable"]
        assert saved == [note]
        assert not got.search.reasons and not got.search.questions and not got.search.defects


@pytest.mark.parametrize("threshold", [10, 20])
def test_derive_documents_both_literal_sources(monkeypatch, threshold):
    tree, change, _ = memory_probe(monkeypatch, threshold=threshold)
    got = mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT, executed=frozenset(),
                    deadline=mf._clock()+2, room=20)
    values = {call["args"][0] for one in got.instances for call in one.bindings.get("calls", [])}
    assert {9, 10, 11, threshold-1, threshold, threshold+1} <= values
    assert "base statements and patch comparison literals" in inspect.getdoc(mf._derive)
