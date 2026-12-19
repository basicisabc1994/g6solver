# SPDX-License-Identifier: Apache-2.0
"""Integration constraints retained while porting discriminating diagnosis."""
import copy
import json
from pathlib import Path

import pytest

from g6.core import selector
from g6.harness import discriminate, verification_search as vs
from g6.workforce import repo_tests


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("mode", ["clean", "transient-dependency", "missing-baseline", "omitted-dependency",
                                  "baseline-race"])
def test_dd1_sparse_dependency_needs_independent_reviewed_bytes(monkeypatch, mode):
    """Matching capture/copy digests cannot authenticate an unchanged tracked dependency."""
    from g6.harness import patch_review
    from tests.harness.test_discriminate import _restored_race

    real_bind, real_manifest = vs.bind_execution, vs._copy_manifest
    repo_args, race, _, live, reviewed, sha = _restored_race(monkeypatch)
    sparse = {"marker.py": sha("new\n")}
    reviewed.update(sparse)
    live.update(reviewed)
    root = Path(repo_args["repo"])
    change = repo_tests.Change(root, "HEAD", "a" * 40, "a" * 40, ("marker.py",),
                               {"marker.py": "old\n"}, {"marker.py": "new\n"}, ("marker.py",), ())
    monkeypatch.setattr(repo_tests, "change", lambda *a, **kw: change)
    monkeypatch.setattr(repo_tests, "snapshot", lambda *a, **kw: dict(sparse))
    monkeypatch.setattr(patch_review, "_closing", lambda *a, **kw: ({}, [], dict(sparse)))
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    monkeypatch.setattr(vs, "bind_execution", real_bind)
    raced = mode == "transient-dependency"
    race[0] = raced

    def capture(change, *, deadline, artefact=None, state=None):
        if artefact is not None:
            return real_manifest(change, deadline=deadline, artefact=artefact)
        if state is not None and mode != "missing-baseline":
            state.update(reviewed)
            if mode == "baseline-race":
                state["marker.py"] = sha("other\n")
        held = {**reviewed, **({"calc.py": sha("def add(a, b):\n    return a - b\n")} if raced else {})}
        if mode == "omitted-dependency":
            del held["calc.py"]
        return held

    monkeypatch.setattr(vs, "_copy_manifest", capture)
    got = patch_review.review_patch(**repo_args)
    [reading] = got["assessment"]["explanations"]
    assert not any(r["stage"] == "integrity" for r in got["assessment"]["reasons"])
    assert reading["consistent_with"] == (["check_stale_or_wrong"] if mode == "clean" else [])
    assert {r["reading"] for r in reading["explanations"]} == (
        {"consistent", "inconsistent"} if mode == "clean" else {"not_decided"})


@pytest.mark.parametrize("mode", ["clean", "transient", "omitted"])
def test_dd1_raw_capture_compares_all_tracked_bytes_with_the_reviewed_tree(monkeypatch, tmp_path, mode):
    """A raw whole-tree baseline covers clean dependencies, including checkout CRLF bytes."""
    import hashlib

    root = tmp_path / "repo"
    root.mkdir()
    for name, data in {"marker.py": b"new\n", "calc.py": b"VALUE = 1\r\n"}.items():
        (root / name).write_bytes(data)
    reviewed = {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                for name in ("marker.py", "calc.py")}
    sparse = {"marker.py": reviewed["marker.py"]}
    change = repo_tests.Change(root, "HEAD", "a" * 40, "a" * 40, (), {}, {}, (), ())

    def git(root, *args, **kwargs):
        if "--stage" in args:
            return b"100644 " + b"a" * 40 + b" 0\tcalc.py\0"
        return b"calc.py\0marker.py\0" if "-co" in args else b""

    real_digest, real_disk = repo_tests._digest, repo_tests._disk
    reads, looks = [0], [0]

    def captured_digest(path):
        if path.name == "calc.py":
            reads[0] += 1
            if mode == "transient" and reads[0] == 2:
                return hashlib.sha256(b"VALUE = 2\r\n").hexdigest()
        return real_digest(path)

    def captured_path(root, rel):
        if rel == "calc.py":
            looks[0] += 1
            if mode == "omitted" and looks[0] == 2:
                return None
        return real_disk(root, rel)

    monkeypatch.setattr(repo_tests, "_git", git)
    monkeypatch.setattr(repo_tests, "snapshot", lambda *a, **kw: dict(sparse))
    monkeypatch.setattr(repo_tests, "_generated_files", lambda *a, **kw: ({}, {}))
    monkeypatch.setattr(repo_tests, "_digest", captured_digest)
    monkeypatch.setattr(repo_tests, "_disk", captured_path)
    if mode == "clean":
        bound = vs.bind_execution(change, sparse, deadline=vs._clock() + 60)
        assert vs._copy_manifest(change, deadline=vs._clock() + 60, artefact=bound) == reviewed
    else:
        with pytest.raises(OSError, match="G6_E_EXECUTION_ARTIFACT_UNAVAILABLE"):
            vs.bind_execution(change, sparse, deadline=vs._clock() + 60)


@pytest.mark.usefixtures("declared_mcp_grants")
@pytest.mark.parametrize("mode", ["clean", "copy-race", "binding-refused", "capture-refused"])
def test_dd2_predictions_leave_the_entire_assessment_and_check_records_unchanged(monkeypatch, mode):
    """Binding and copy refusals are identical with and without predictions."""
    from g6.harness import patch_review
    from tests.harness.test_discriminate import _restored_race

    repo_args, race, executions, _, _, _ = _restored_race(monkeypatch, bind=mode != "binding-refused")
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "synthetic"})
    monkeypatch.setattr(patch_review.time, "monotonic", lambda: 1.0)
    monkeypatch.setattr(vs, "_clock", lambda: 1.0)
    if mode == "capture-refused":
        def refused(*args, **kwargs):
            raise repo_tests.RepoRefused("G6_E_INPUT_VALIDATION", "synthetic capture refusal")
        monkeypatch.setattr(repo_tests, "_copy_snapshot", refused)
    race[0] = mode == "copy-race"
    plain_args = copy.deepcopy(repo_args)
    del plain_args["proposed_checks"][0]["explanations"]
    plain = patch_review.review_patch(**plain_args)
    expected_runs = 0 if mode == "copy-race" else 1
    assert len(executions) == expected_runs
    predicted = patch_review.review_patch(**repo_args)
    assert len(executions) == 2 * expected_runs
    if mode == "clean":
        assert predicted["assessment"]["explanations"][0]["observed"] == "not_refuted"
    predicted_assessment = copy.deepcopy(predicted["assessment"])
    predicted_assessment.pop("explanations")
    assert predicted_assessment == plain["assessment"]
    for key in ("completion_state", "reliability_label", "warning_card", "gate"):
        assert predicted[key] == plain[key]
    if mode != "clean":
        assert {r["reading"] for r in predicted["assessment"]["explanations"][0]["explanations"]} == {"not_decided"}


@pytest.mark.parametrize("predictions", [False, True], ids=["plain-control", "request-local"])
def test_dd3_saved_review_omits_prediction_text_but_reply_keeps_it(monkeypatch, tmp_path, predictions):
    """Durable review bytes and their source digest must exclude caller explanations."""
    from g6.core import cloud_consent as cloud, storage
    from g6.mcp import review_reply

    monkeypatch.setattr(storage, "state_path", lambda *parts: tmp_path.joinpath(*parts))
    reply = {"assessment": {"outcome": "insufficient_evidence", "report": "review"}}
    if predictions:
        stated = [{"id": "one", "said": "PRIVATE EXPLANATION", "predicts": "not_refuted"},
                  {"id": "two", "said": "OTHER EXPLANATION", "predicts": "unconfirmed_failure"}]
        reply["assessment"]["explanations"] = [discriminate.read(
            discriminate.explanations(stated, "change"), "not_refuted", check="caller",
            requirement="diagnosis", intent="change")]
    original = copy.deepcopy(reply)
    saved = review_reply.save(reply, "dd3")
    assert saved is not None
    review_reply.record("dd3", reply, [cloud.Source.text("fixture:dd3", "review", "review")])
    raw = Path(saved).read_text(encoding="utf-8")
    assert "PRIVATE EXPLANATION" not in raw and '"predicts"' not in raw
    assert json.loads(raw) == {"assessment": {"outcome": "insufficient_evidence", "report": "review"}}
    assert reply == original
    assert review_reply.carried("dd3") is not None


def test_diagnosis_keeps_top_level_placeholders_and_adds_nested_fields():
    reply = selector.select("my patch broke a test", "diagnose", last_outcome="defect_detected")
    assert reply["next"]["fill"] == ["repo", "task", "requirements.0.text", "proposed_checks.0.source"]
    assert "repo" in reply["next"]["say"] and "task" in reply["next"]["say"]
    assert discriminate.SAY in reply["next"]["say"]


def test_explanations_do_not_extend_the_persisted_check_record():
    check = copy.deepcopy(discriminate.CHECK)
    check["source"] = "def test_case():\n    assert True\n"
    [with_predictions] = vs.proposed_checks([check], {"diagnosis"})
    del check["explanations"]
    [plain] = vs.proposed_checks([check], {"diagnosis"})
    assert with_predictions.explanations
    assert with_predictions.model_dump() == plain.model_dump() == check


def test_duplicate_check_ids_still_stop_before_any_execution(monkeypatch):
    check = copy.deepcopy(discriminate.CHECK)
    check["source"] = "def test_case():\n    assert True\n"
    [one] = vs.proposed_checks([check], {"diagnosis"})
    change = repo_tests.Change(Path("."), "HEAD", "a" * 40, "a" * 40, (), {}, {}, (), ())

    def unexpected(*args, **kwargs):
        raise AssertionError("a duplicate id reached execution")

    monkeypatch.setattr(vs, "_run_check", unexpected)
    with pytest.raises(ValueError, match="ids must be unique"):
        vs.search(change, [one, one], {one.id: "test_case.py"}, deadline=1e18, artifact="a" * 64)


def test_two_admitted_checks_get_their_own_prediction_readings(monkeypatch):
    """Swapping one check's observation for the other's must change the readings."""
    from g6.core.ledger import digest
    from tests.harness.test_discriminate import _attributed_stage

    failed_source = "def test_failed():\n    assert False\n"
    passed_source = "def test_passed():\n    assert True\n"
    checks = vs.proposed_checks([
        {**copy.deepcopy(discriminate.CHECK), "id": "caller", "source": failed_source},
        {**copy.deepcopy(discriminate.CHECK), "id": "other", "source": passed_source},
    ], {"diagnosis"})
    stage = _attributed_stage(monkeypatch, {
        failed_source: {"patch": "failed", "base": "passed"},
        passed_source: {"patch": "passed", "base": "passed"},
    })
    before = vs.ExecutionSnapshot({}, {})
    change = repo_tests.Change(Path("."), "HEAD", "a" * 40, "a" * 40, (), {}, {}, (), ())
    searched = vs.search(change, checks, {"caller": "test_failed.py", "other": "test_passed.py"},
                         deadline=1e18, artifact=digest(before), before=before)
    readings = [discriminate.read(one.explanations, activity["result"], check=one.id,
                                 requirement=one.requirement_id, intent=one.intent,
                                 attributable=vs.attributed(activity, digest(before)))
                for one, activity in searched.checked]
    assert len(stage.calls) == 4
    assert [row["observed"] for row in readings] == ["unconfirmed_failure", "not_refuted"]
    assert [row["consistent_with"] for row in readings] == [["patch_wrong_for_case"], ["check_stale_or_wrong"]]


@pytest.mark.usefixtures("declared_mcp_grants")
def test_empty_diff_keeps_the_current_proposer_skip(monkeypatch):
    """The older collision fixture has no patch for today's proposer to inspect."""
    from g6.harness.patch_review import NO_CHANGE_SKIP
    from tests.harness.test_discriminate import _colliding_review

    monkeypatch.setattr(vs, "reserved_id", lambda ident, **kw: False)
    got, stage = _colliding_review(monkeypatch)
    assert len(stage.calls) == 2  # The caller's check runs; the empty diff gives the proposer nothing to add.
    assert any(row.get("reason") == NO_CHANGE_SKIP
               for row in got["assessment"]["completion"]["activities"])
    [reading] = got["assessment"]["explanations"]
    assert reading["consistent_with"] == ["patch_wrong_for_case"]
    assert [row["reading"] for row in reading["explanations"]] == ["consistent", "inconsistent"]


@pytest.mark.usefixtures("declared_mcp_grants")
def test_reviewed_byte_attribution_ignores_advisory_collection(monkeypatch):
    """A restored copy race must not borrow attribution from a clean earlier run."""
    from g6.harness.patch_review import review_patch
    from tests.harness.test_discriminate import _restored_race

    arguments, race, executions, live, reviewed, sha = _restored_race(monkeypatch)
    # ADAPTED: the current collector is advisory; this fixture records check executions only.
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "not recorded"})
    control = review_patch(**arguments)
    assert control["assessment"]["explanations"][0]["consistent_with"] == ["check_stale_or_wrong"]
    race[0] = True
    raced = review_patch(**arguments)
    assert live == reviewed
    assert not any(row["stage"] == "integrity" for row in raced["assessment"]["reasons"])
    # The same copy gate applies with and without predictions; only the clean control executes.
    assert executions == [(sha("def add(a, b):\n    return a + b\n"), False)]
    assert {row["reading"] for row in raced["assessment"]["explanations"][0]["explanations"]} == {"not_decided"}


@pytest.mark.usefixtures("declared_mcp_grants")
def test_disagreeing_manifest_does_not_bind_a_diagnosis_run(monkeypatch):
    """A capture inconsistent with the reviewed bytes leaves all predictions undecided."""
    from g6.harness.patch_review import review_patch
    from tests.harness.test_discriminate import _restored_race

    real_bind = vs.bind_execution
    arguments, race, executions, live, reviewed, sha = _restored_race(monkeypatch)
    monkeypatch.setattr(vs, "bind_execution", real_bind)
    bad = "def add(a, b):\n    return a - b\n"
    monkeypatch.setattr(vs, "_copy_manifest", lambda *a, **kw: {"calc.py": sha(bad)})
    # ADAPTED: collection is separate from the fake check executor on today's API.
    monkeypatch.setattr(repo_tests, "collect", lambda *a, **kw: {"status": "uncertain", "reason": "not recorded"})
    race[0] = True
    got = review_patch(**arguments)
    [reading] = got["assessment"]["explanations"]
    assert executions == [(sha(bad), True)]
    assert live == reviewed and reading["consistent_with"] == []
    assert not any(row["stage"] == "integrity" for row in got["assessment"]["reasons"])
    assert {row["reading"] for row in reading["explanations"]} == {"not_decided"}
