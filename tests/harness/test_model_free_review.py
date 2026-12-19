# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Slice A readings remain notes, with bounded existing-runner execution and W1a custody."""
import hashlib
import json
import time
from dataclasses import replace

import pytest

from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.harness import patch_report, patch_review, probe_custody
from g6.harness import verification_search as vs, verification_templates as vt
from g6.harness.behaviour_runner import ExecutableSource
from tests.harness.test_model_free_derive import DOC, trees  # noqa: F401
from tests.harness.test_confirmed_enforcement import _timeless
from tests.harness.test_patch_review import Recorded, repo, result  # noqa: F401

pytestmark = pytest.mark.usefixtures("declared_mcp_grants")


@pytest.fixture
def mf(monkeypatch):
    from g6.harness import model_free_probes
    monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", "on")
    return model_free_probes


@pytest.fixture
def setup_probe(mf, trees, monkeypatch):
    tree, change = trees({"m.py": DOC}, {"m.py": DOC.replace("n * 2", "n * 3")})
    monkeypatch.setattr(vt.Tree, "read", classmethod(lambda cls, *a, **kw: tree))
    derived = mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT, executed=frozenset(),
                        deadline=time.monotonic() + 20, room=20)
    return tree, change, derived


def fake_runs(monkeypatch, *, error=False, unstable=False, failure=False):
    calls = []
    def run(change, placed, source, node, *, at_base, timeout_s, **kwargs):
        calls.append((at_base, source, timeout_s))
        n = sum(base for base, _, _ in calls)
        value = 6 if not at_base else 5 if unstable and n % 2 == 0 else 4
        return {"result": "error" if error and not at_base else "failed" if failure and not at_base else "passed", "detail": "recorded",
                "verdict": "passed", "seconds": 0.01, "tree_digest": ("b" if at_base else "c") * 64,
                "observations": [{"input": {"args": [2], "kwargs": {}}, "output": value}],
                "output": "RAW BASE" if at_base else "RAW PATCH", "execution_artifact": {"sha256": "d" * 64}}
    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "reading", lambda ran, node: ran)
    monkeypatch.setattr(vs, "_guarded", lambda change, ran, found: found)
    return calls


def run_probe(mf, setup_probe, **kwargs):
    tree, change, derived = setup_probe
    return mf.run(tree.root, change, derived, config={}, deadline=time.monotonic() + 300,
                  artifact="e" * 64, before={}, roots=(), session_folder=kwargs.pop("session_folder", None), **kwargs)


def test_M8_patch_only_error_is_a_note(mf, setup_probe, monkeypatch):
    fake_runs(monkeypatch, error=True)
    got = run_probe(mf, setup_probe)
    assert got.search.notes
    assert not got.search.reasons and not got.search.questions and not got.search.defects and not got.search.next_actions
    evaluated = [{"id": mf.RESERVED_REQUIREMENT}]
    vs.annotate(evaluated, got.search)
    assert evaluated == [{"id": mf.RESERVED_REQUIREMENT}]
    assert all(got.prepared.origins[c.id].note_only for c in got.prepared.checks)
    assert all(type(c.source) is ExecutableSource for c in got.prepared.checks)
    assert not got.prepared.symbolic
    example = next(n for n in got.search.notes if n["template"] == "example.v1")
    assert example["inputs"] == [{"args": [2], "kwargs": {}}]
    assert example["outputs"]["patch"]["output"] == "RAW PATCH"
    assert example["outputs"]["base"]["output"] == "RAW BASE"


def test_M9_repository_import_contract_is_only_a_note(mf, trees, monkeypatch):
    contract = "[importlinter]\nroot_package = pkg\n[importlinter:contract:layers]\nname = layers\ntype = layers\nlayers =\n    pkg.upper\n    pkg.lower\n"
    base = {".importlinter": contract, "pkg/__init__.py": "", "pkg/upper.py": "X=1\n", "pkg/lower.py": "X=1\n"}
    tree, change = trees(base, {**base, "pkg/lower.py": "import pkg.upper\nX=1\n"})
    monkeypatch.setattr(vt.Tree, "read", classmethod(lambda cls, *a, **kw: tree))
    derived = mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT, executed=frozenset(),
                        deadline=time.monotonic() + 20, room=20)
    assert [i.template for i in derived.instances] == ["forbidden_dependency.v1"]
    got = mf.run(tree.root, change, derived, config={}, deadline=time.monotonic()+300,
                 artifact="e"*64, before={}, roots=(), session_folder=None)
    assert got.search.notes[0]["result"] == "counterexample"
    assert not got.prepared.structural[0]["normative"]
    assert not got.search.reasons and not got.search.questions


def test_M11_no_model_calls_and_M12_attempt_budget(mf, setup_probe, monkeypatch):
    calls = fake_runs(monkeypatch)
    tree, change, derived = setup_probe
    example = next(i for i in derived.instances if i.template == "example.v1")
    differential = next(i for i in derived.instances if i.template == "differential.v1")
    extra = [example.model_copy(update={"id": "example-extra"}), *[
        differential.model_copy(update={"id": f"diff-extra-{n}"}) for n in range(3)]]
    setup_probe = (tree, change, replace(derived, instances=[*derived.instances, *extra]))
    reservations = []
    def reserve():
        reservations.append(1)
        return len(reservations) <= 2
    from g6.core.model_calls import counting
    with counting(before_call=lambda: pytest.fail("backend request forbidden")) as metered:
        got = run_probe(mf, setup_probe, attempts=reserve)
    assert metered() == 0
    assert len(calls) == 2
    assert got.not_reached
    report_note = {"check": "person probe report", "reason": "no session folder"}
    assert report_note in got.not_reached
    assert all(row["reason"] == "budget" for row in got.not_reached if row != report_note)
    assert all(a.get("model_calls", 0) == 0 for a in got.search.activities)


@pytest.mark.parametrize("left,config,why", [(149, {}, "time"), (300, {"mode": "fast"}, "fast mode")])
def test_M12_time_and_fast_skips_name_each_instance(mf, setup_probe, monkeypatch, left, config, why):
    calls = fake_runs(monkeypatch)
    tree, change, derived = setup_probe
    got = mf.run(tree.root, change, derived, config=config, deadline=time.monotonic()+left,
                 artifact="e"*64, before={}, roots=(), session_folder=None)
    assert calls == []
    assert {r["check"] for r in got.not_reached} == {i.id for i in derived.instances}
    assert all(r["reason"] == why for r in got.not_reached)
    monkeypatch.setattr(mf, "derive", lambda *a, **kw: pytest.fail("stage began without its margin"))
    skipped = mf.stage(tree.root, change, config=config, deadline=time.monotonic()+left,
                       artifact="e"*64, before={})
    assert skipped.not_reached and skipped.not_reached[0]["reason"] == why


def test_M14_custody_exact_bytes_outputs_commands_digests(mf, setup_probe, monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    folder = tmp_path / "state" / "completion_loop" / ("1"*32)
    folder.mkdir(parents=True)
    calls = fake_runs(monkeypatch)
    got = run_probe(mf, setup_probe, session_folder=folder)
    saved = got.custody[0]
    assert saved.status == "saved"
    source = next(source.encode() for _, source, _ in calls if hashlib.sha256(source.encode()).hexdigest() == saved.check_sha256)
    assert saved.check_sha256 == hashlib.sha256(source).hexdigest()
    assert probe_custody.load(folder, saved.check_sha256) == source
    manifest = json.loads((folder / "probe_custody" / "manifests" / (saved.manifest_sha256+".json")).read_text())
    assert manifest["artifact_sha256"] == "e"*64
    assert manifest["sources"] == {}
    metadata = manifest["metadata"]
    assert metadata["patched_tree_digest"] == "c"*64 and metadata["base_tree_digest"] == "b"*64
    assert metadata["command"] and metadata["at_base_command"] and metadata["quotes"]
    assert metadata["authenticated"] is False
    assert {"base.out", "patch.out", "base_again.out"} <= manifest["outputs"].keys()
    output = manifest["outputs"]["patch.out"]["retained_sha256"]
    assert b"RAW PATCH" in (folder / "probe_custody" / "outputs" / (output+".bin")).read_bytes()
    assert len(got.custody) <= 4


def test_M15_repair_loads_same_source_patch_only_reuses_base(mf, setup_probe, monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    folder = tmp_path / "state" / "completion_loop" / ("2"*32)
    folder.mkdir(parents=True)
    calls = fake_runs(monkeypatch)
    prior = run_probe(mf, setup_probe, session_folder=folder)
    calls.clear()
    tree, change, derived = setup_probe
    empty = replace(derived, instances=[])
    got = mf.run(tree.root, change, empty, config={}, deadline=time.monotonic()+300, artifact="f"*64,
                 before={}, roots=(), session_folder=folder, retained=prior.retained)
    assert calls and all(not at_base for at_base, _, _ in calls)
    assert got.search.notes[0]["check_sha256"] == prior.retained[0]["check_sha256"]
    assert hashlib.sha256(calls[0][1].encode()).hexdigest() == prior.retained[0]["check_sha256"]
    assert got.custody and got.custody[0].status == "saved"
    assert got.custody[0].artifact_sha256 == "f"*64


def test_M19_unstable_base_is_not_a_difference(mf, setup_probe, monkeypatch):
    fake_runs(monkeypatch, unstable=True)
    got = run_probe(mf, setup_probe)
    diff = next(n for n in got.search.notes if n["template"] == "differential.v1")
    assert diff.get("unstable") and not diff.get("differences")
    assert not got.search.reasons


def test_M23_reading_exception_is_activity_error(mf, setup_probe, monkeypatch):
    fake_runs(monkeypatch)
    def broken(*args):
        raise RuntimeError("reading fixture")
    monkeypatch.setattr(vs, "reading", broken)
    got = run_probe(mf, setup_probe)
    assert all(a["result"] == "error" and "RuntimeError" in a["reason"] for a in got.search.activities)
    assert all("not callable" not in a["reason"] for a in got.search.activities)


def test_M25_leads_are_bounded_observations_without_prose(mf, setup_probe, monkeypatch):
    fake_runs(monkeypatch)
    got = run_probe(mf, setup_probe)
    leads = mf.leads(got)
    assert leads and len(json.dumps(leads, ensure_ascii=True)) <= 1500
    assert "Caf" not in json.dumps(leads) and "source" not in json.dumps(leads)
    assert all(set(n) <= {"binding", "input", "base", "patch", "provenance"} for n in leads)


def test_M26_isolation_unavailable_stays_in_notes(mf, setup_probe, monkeypatch):
    def refused(*a, **kw):
        from g6.workforce.repo_tests import RepoRefused
        raise RepoRefused(ISOLATION_UNAVAILABLE, "fixture no boundary")
    monkeypatch.setattr(vs, "_run_check", refused)
    got = run_probe(mf, setup_probe)
    assert any(r["reason"] == "unavailable" for r in got.not_reached)
    assert not got.search.reasons


def test_M7_P2_exact_outcome_and_words_and_M11_zero_requests(repo, monkeypatch, mf):
    # Correct intended change; the unchanged base example is deliberately stale.
    (repo / "calc.py").write_text('def add(a, b):\n    return a - b\n' + DOC)
    from tests.harness.test_patch_review import _git
    _git(repo, "add", "calc.py")
    _git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false", "commit", "-qm", "example")
    (repo / "calc.py").write_text((repo / "calc.py").read_text().replace("return a - b", "return a + b").replace(
        "return n * 2", "return n * 3 if n > 10 else n * 3"))
    Recorded(monkeypatch, default=result(["test_calc.py::test_add", "test_calc.py::test_negative"]))
    fake_runs(monkeypatch)
    class NoModel:
        def complete(self, *a, **kw):
            pytest.fail("model request forbidden")
        complete_with_images = complete
    args = dict(task="Intentionally return addition and triple f", requirements=[{"id": "R", "text": "sum", "checks": ["test_calc.py::test_add"]}], llm=NoModel())
    # LEAD NOTE 2026-12-06: 490ad49f (beside #66 in the rc) runs the proposer by default when no search is
    # named and a model is available, which adds its activity to the report; the on side names the templates-on search,
    # so the comparison is probes on against probes off, as at the #66 tip.
    on = patch_review.review_patch(repo, **args, search={"templates": True})
    off = patch_review.review_patch(repo, **args, search={"templates": False})
    assert on["ok"], on
    assert off["ok"], off
    a, b = on["assessment"], off["assessment"]
    for key in ("outcome", "summary", "reasons", "requirements", "next_actions", "unknowns"):
        assert a[key] == b[key], key
    for key in ("open_questions", "defects_reproduced"):
        assert a["completion"][key] == b["completion"][key], key
    assert a["completion"]["probe_notes"]["readings"]
    assert _timeless(a["report"]) == _timeless(b["report"]) and a["card"] == b["card"]
    assert on["warning_card"] == off["warning_card"]


@pytest.mark.parametrize("control", ["off", "templates"])
def test_M21_off_controls_do_not_bind_or_derive(repo, monkeypatch, mf, control):
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    Recorded(monkeypatch, default=result(["test_calc.py::test_add"]))
    def forbidden(*a, **kw):
        pytest.fail("disabled probe work")
    monkeypatch.setattr(mf, "derive", forbidden)
    monkeypatch.setattr(vs, "bind_execution", forbidden)
    if control == "off":
        monkeypatch.setenv("G6_W1_REVIEW", "off")
    got = patch_review.review_patch(repo, task="sum", requirements=[], search={"templates": control != "templates"})
    assert got["ok"], got
    assert "probe_notes" not in got["assessment"]["completion"]


def test_M20_preexisting_defect_skips_derivation(repo, monkeypatch, mf):
    (repo / "calc.py").write_text("def add(a, b):\n    return a * b\n")
    Recorded(monkeypatch, default=result(failed=["test_calc.py::test_add"], messages={"test_calc.py::test_add": "AssertionError"}))
    monkeypatch.setattr(mf, "derive", lambda *a, **kw: pytest.fail("derive after defect"))
    got = patch_review.review_patch(repo, task="sum", requirements=[{"id": "R", "text": "sum", "checks": ["test_calc.py::test_add"]}])
    assert got["ok"], got
    assert got["assessment"]["outcome"] == "defect_detected"


def test_M24_projection_and_person_report(mf, setup_probe, monkeypatch):
    fake_runs(monkeypatch)
    got = run_probe(mf, setup_probe)
    assessment = {"completion": {"probe_notes": mf.notes(got)}, "report": "base words"}
    author = patch_report.project({"assessment": assessment})
    assert author["assessment"]["completion"]["probe_notes"] == {"count": len(got.search.notes), "held_for_person": True}
    assert patch_report.project(author) == author
    assert "RAW" not in json.dumps(author) and "m.f" not in json.dumps(author)
    person = patch_report.probe_report(assessment)
    assert "G6 observed, not counted" in person and "m.f" in person
    assert assessment["completion"]["probe_notes"]["readings"]


def test_M7_P2_reply_exact_words_without_git(mf, setup_probe, monkeypatch):
    fake_runs(monkeypatch)
    probes = run_probe(mf, setup_probe)
    change = setup_probe[1]
    gate = {"findings": [], "receipts": [], "verdict": "allow"}
    args = (change, [], [], [], [], [], [], {}, gate, [], "e"*64, "", {}, time.monotonic())
    on = patch_review._reply(*args, probe_notes=mf.notes(probes))
    off = patch_review._reply(*args)
    a, b = on["assessment"], off["assessment"]
    assert a["outcome"] == b["outcome"] == "supported_within_scope"
    for key in ("summary", "reasons", "requirements", "next_actions", "unknowns", "card", "report"):
        assert a[key] == b[key]
    for key in ("open_questions", "defects_reproduced"):
        assert a["completion"][key] == b["completion"][key]
    assert on["warning_card"] == off["warning_card"]
    assert a["completion"]["probe_notes"]["readings"]


def test_M12_ten_attempts_and_M14_four_saves(mf, setup_probe, monkeypatch):
    calls = fake_runs(monkeypatch, failure=True)
    tree, change, derived = setup_probe
    differential = next(i for i in derived.instances if i.template == "differential.v1")
    example = next(i for i in derived.instances if i.template == "example.v1")
    instances = [i.model_copy(update={"id": f"probe-{n}"}) for n, i in enumerate(
        [example, example, differential, differential, differential, differential])]
    got = run_probe(mf, (tree, change, replace(derived, instances=instances)))
    assert len(calls) == 10
    assert len(got.custody) == 4
    assert got.not_reached


def test_M12_stage_allowance_includes_derivation_and_binding(mf, setup_probe, monkeypatch):
    tree, change, derived = setup_probe
    now = [1000.0]
    monkeypatch.setattr(mf, "_clock", lambda: now[0])
    monkeypatch.setattr(vs, "_clock", lambda: now[0])
    monkeypatch.setattr(vt, "_clock", lambda: now[0])
    def derive(*a, **kw):
        now[0] += 2
        return derived
    def bind(*a, **kw):
        now[0] += 20
        return {}
    monkeypatch.setattr(mf, "derive", derive)
    monkeypatch.setattr(vs, "bind_execution", bind)
    calls = []
    def run(*a, **kw):
        calls.append(kw["timeout_s"])
        now[0] += kw["timeout_s"]
        return {"result": "passed", "detail": "fixture", "tree_digest": "", "seconds": kw["timeout_s"]}
    monkeypatch.setattr(vs, "_run_check", run)
    monkeypatch.setattr(vs, "reading", lambda ran, node: ran)
    monkeypatch.setattr(vs, "_guarded", lambda change, ran, found: found)
    mf.stage(tree.root, change, config={}, deadline=1300, artifact="e"*64, before={})
    assert now[0] <= 1060
    assert calls and max(calls) <= 20


def test_M24_raw_json_holds_counts_only(mf, setup_probe, monkeypatch):
    fake_runs(monkeypatch)
    got = run_probe(mf, setup_probe)
    args = (setup_probe[1], [], [], [], [], [], [], {}, {"findings": [], "receipts": []}, [], "e"*64, "", {}, time.monotonic())
    reply = patch_review._reply(*args, probe_notes=mf.notes(got))
    wire = json.loads(json.dumps(reply))
    held = wire["assessment"]["completion"]["probe_notes"]
    assert held == {"count": len(got.search.notes), "held_for_person": True}
    assert "m.f" not in json.dumps(wire)


def test_M7_completion_and_unknowns_also_exclude_note_activities(mf, setup_probe, monkeypatch):
    fake_runs(monkeypatch)
    got = run_probe(mf, setup_probe)
    done = vs.completion([], [], [], [], [], got.search, artifact="e"*64, base_commit="a"*40,
                         templates=got.prepared)
    assert done["preservation"] == [{"obligation": "the repository's tests that touch the changed modules",
        "provenance": "repository_stated", "result": "not run", "regressions": []}]
    assert done["activities"] == []
    assert done["probe_notes"]["readings"]
    assert vs.stopped_unknowns([dict(result="error", stopped="probe", reason="fixture", note_only=True)]) == []


@pytest.mark.parametrize("skip", ["integrity", "tier_1", "tier_2"])
def test_M20_stage_never_derives_after_prior_nonaccept(mf, setup_probe, monkeypatch, skip):
    tree, change, _ = setup_probe
    monkeypatch.setattr(mf, "derive", lambda *a, **kw: pytest.fail("unexpected derivation"))
    got = mf.stage(tree.root, change, config={}, deadline=time.monotonic()+300, artifact="e"*64, before={}, skip=skip)
    assert got.not_reached == [{"check": "model-free probes", "reason": skip}]


def test_M21_stage_off_controls_are_exact_noops(mf, setup_probe, monkeypatch):
    tree, change, _ = setup_probe
    monkeypatch.setattr(mf, "derive", lambda *a, **kw: pytest.fail("unexpected derivation"))
    monkeypatch.setattr(vs, "bind_execution", lambda *a, **kw: pytest.fail("unexpected binding"))
    args = dict(deadline=time.monotonic()+300, artifact="e"*64, before={})
    assert mf.stage(tree.root, change, config={"templates": False}, **args) is None
    monkeypatch.setenv("G6_W1_REVIEW", "off")
    assert mf.stage(tree.root, change, config={}, **args) is None


def test_M12_static_reading_has_a_process_window(mf, setup_probe, monkeypatch):
    tree, change, _ = setup_probe
    windows = []
    def within(seconds, read):
        windows.append(seconds)
        return read()
    from g6.workforce import repo_tests
    monkeypatch.setattr(repo_tests, "within", within)
    mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT, executed=frozenset(),
              deadline=time.monotonic()+300, room=20)
    assert windows and 0 < windows[0] <= 2


def test_M13_retained_probes_also_obey_remaining_room(mf, setup_probe, monkeypatch, tmp_path):
    tree, change, _ = setup_probe
    calls = fake_runs(monkeypatch)
    empty = mf.derive(tree, change, requirement_id=mf.RESERVED_REQUIREMENT, executed=frozenset(),
                      deadline=time.monotonic()+20, room=0)
    got = mf.run(tree.root, change, empty, config={}, deadline=time.monotonic()+300,
                 artifact="e"*64, before={}, retained=[{"check_sha256": "f"*64}], session_folder=tmp_path)
    assert not calls
    assert any(row["check"] == "f"*64 and row["reason"] == "budget" for row in got.not_reached)


def test_M24_person_report_is_saved_without_author_leak(mf, setup_probe, monkeypatch, tmp_path):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "state"))
    folder = tmp_path / "state" / "completion_loop" / ("3"*32)
    folder.mkdir(parents=True)
    fake_runs(monkeypatch)
    got = run_probe(mf, setup_probe, session_folder=folder)
    path = folder / "model_free_probes" / ("e"*64) / "report.md"
    assert path.is_file()
    assert "G6 observed, not counted" in path.read_text() and "m.f" in path.read_text()
    assert "m.f" not in json.dumps(mf.notes(got))


def test_M7_stage_read_refusal_cannot_refuse_the_review(mf, setup_probe, monkeypatch):
    from g6.workforce.repo_tests import RepoRefused
    def refused(*a, **kw):
        raise RepoRefused("G6_E_INPUT_VALIDATION", "probe fixture read refused")
    monkeypatch.setattr(vs, "_run_check", refused)
    got = run_probe(mf, setup_probe)
    assert got.not_reached
    assert not got.search.reasons and not got.search.questions


@pytest.mark.parametrize("setting", [None, "off", "invalid", "on"])
def test_probe_default_on_setting(mf, monkeypatch, setting):
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    if setting is None:
        monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    else:
        monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", setting)
    assert mf.enabled({}) is (setting != "off")


@pytest.mark.parametrize("setting", ["off", "OFF"])
def test_stage_is_off_with_explicit_off(mf, monkeypatch, setting):
    from pathlib import Path
    from types import SimpleNamespace

    if setting is None:
        monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    else:
        monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", setting)
    monkeypatch.setattr(mf, "derive", lambda *a, **kw: pytest.fail("disabled probe derivation"))
    monkeypatch.setattr(vs, "bind_execution", lambda *a, **kw: pytest.fail("disabled probe binding"))
    change = SimpleNamespace(files=("m.py",))
    assert mf.stage(Path.cwd(), change, config={}, deadline=time.monotonic()+300,
                    artifact="e"*64, before={}) is None


def test_stage_off_is_identical_to_070c9285(repo, monkeypatch, mf):
    import ast
    import copy
    import subprocess
    from pathlib import Path
    from types import SimpleNamespace
    from uuid import UUID

    # W5-1: absence now enables probes; this historical comparison needs explicit off.
    monkeypatch.setenv("G6_W1_MODEL_FREE_PROBES", "off")
    now = time.monotonic()
    monkeypatch.setattr(patch_review, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(patch_review, "uuid", SimpleNamespace(uuid4=lambda: UUID(int=1)))
    # Both reviews call the one change-map helper alike, and its time budget is spent on the real clock: change_map
    # measures it against a deadline set on the stand-in clock above, so the time since `now`, the first review's
    # included, was charged to the second review's map, which then ran out on a slow runner where the first's did not
    # (Linux CI); and repo_tests.within gives the map two real seconds in each review. Each review gets the one map,
    # made once, for the same request.
    maps = []
    neighbourhood = patch_review._change_neighbourhood

    def made_once(*args, **kwargs):
        if not maps:
            maps.append(((args, kwargs), neighbourhood(*args, **kwargs)))
        assert (args, kwargs) == maps[0][0]
        return copy.deepcopy(maps[0][1])

    monkeypatch.setattr(patch_review, "_change_neighbourhood", made_once)
    (repo / "calc.py").write_text("def add(a, b):\n    return a + b\n")
    recorder = Recorded(monkeypatch, default=result(["test_calc.py::test_add", "test_calc.py::test_negative"]))
    monkeypatch.setattr(mf, "derive", lambda *a, **kw: pytest.fail("disabled probe derivation"))
    monkeypatch.setattr(vs, "bind_execution", lambda *a, **kw: pytest.fail("disabled probe binding"))
    monkeypatch.setattr(vs, "_run_check", lambda *a, **kw: pytest.fail("disabled probe runner"))
    root = Path(__file__).resolve().parents[2]
    # LEAD NOTE 2026-12-03 (rc-0.4.0 merge of #66): the reference is the code before this stage. In the 0.4.0 rc that
    # is the rc base d5dbee80, not 070c9285: the rc changed review_patch/_assess/_reply itself (touched-test selection
    # fields and notes, 43192948; the proposer activity, #30). Outside the sandbox the merged stage-off reply differed
    # from 070c9285 only by those rc fields; the probe guards above never fired. Assertions unchanged.
    # LEAD NOTE 2026-12-04 (rc-0.4.0 merge of #70): the clarity port added evidence_status to each activity and
    # rewrote the report text inside review_patch/_reply, so the code before this stage is now f8b96f23 (d5dbee80 plus
    # #70, a parent in the rc history). Outside the sandbox the stage-off reply differed from d5dbee80 only by those
    # #70 fields; the probe guards above never fired. Assertions unchanged.
    source = subprocess.check_output(
        ["git", "-C", str(root), "show", "f8b96f23:src/g6/harness/patch_review.py"], encoding="utf-8")
    baseline = ast.parse(source)
    baseline.body = [node for node in baseline.body if isinstance(node, ast.FunctionDef)
                     and node.name in ("review_patch", "_assess", "_reply")]
    namespace = dict(vars(patch_review))
    exec(compile(baseline, "070c9285:patch_review.py", "exec"), namespace)
    args = dict(task="sum", requirements=[{"id": "R", "text": "sum", "checks": ["test_calc.py::test_add"]}])
    expected = namespace["review_patch"](repo, **args)
    expected_calls = (list(recorder.calls), list(recorder.at_base_calls))
    recorder.calls.clear()
    recorder.at_base_calls.clear()
    actual = patch_review.review_patch(repo, **args)
    assert actual["ok"] and expected["ok"], (actual, expected)
    assert (recorder.calls, recorder.at_base_calls) == expected_calls
    assert "probe_notes" not in actual["assessment"]["completion"]
    # W5-2 is additive even when probes are off; compare the historical fields.
    assert actual["assessment"]["completion"].pop("follow_up") == []
    # LEAD NOTE 2026-12-06: 63c7bd43 the additive scope.selection_audit (the audit's lines with their kinds; the
    # recorded runs give no loading record), pinned to its exact value and set aside, as W5-2's follow_up is above.
    assert actual["assessment"]["scope"].pop("selection_audit") == [
        {"kind": "loading_unknown", "line": "test_calc.py: changed-code loading unknown; not counted"}]
    # LEAD NOTE 2026-12-07: ec128572 (custody; merged at b06dd638) keeps custody metadata on the derived observation
    # even with probes off; the recorded stand-in supplies neither value, and the frozen producer omitted both. Every
    # refusal (G6_E_EVIDENCE_NO_NEGATIVE_CONTROL included), verdict and the whole-reply comparison stay as they were.
    observed = expected["assessment"]["requirement_evidence"]["observed"]
    assert len(observed) == 1 and observed[0]["run"] == ["derived"]
    observed[0].update(custody_receipt="", source_before="")
    assert _timeless(json.dumps(actual, sort_keys=True)) == _timeless(json.dumps(expected, sort_keys=True))
