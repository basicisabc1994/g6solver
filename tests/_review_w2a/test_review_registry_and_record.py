"""Review 1 of W2a (8a8a758d): the add-only registry change against base 2d9a37f6 (read with `git show`, read
only), the contract's kind list, and the writers on a real ProjectRecord in a temporary G6_HOME.
test_finding_* fail on this commit; test_control_* pass."""
import hashlib
import importlib.util
import re
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness.workflow import typed_schema as head

TREE = Path(__file__).resolve().parents[2]
BASE = "2d9a37f6"
BRIEFED = {"mode_selected": {"self_view_event": "H?"}, "control_decision": {"self_view_event": "H?"},
           "composition_selected": {"self_view_event": "H?", "score": "N?"}}
SELF_VIEW = dict(point="E[prompt,stop,review,repair]", view_sha256="H", status="E[complete,partial,unavailable]",
                 events_read="U", sources="H[]", truncated="B", delivered="E[prompt_context,stop_reason,none]",
                 summary_sha256="H?", summary_chars="U")


def _show(path):
    done = subprocess.run(["git", "-C", str(TREE), "show", f"{BASE}:{path}"], capture_output=True, check=False)
    if done.returncode:
        pytest.skip("the base commit cannot be read with git here")
    return done.stdout.decode("utf-8")


def _module(path):
    namespace = {"__name__": "review_w2a_base_" + Path(path).stem}
    exec(compile(_show(path), path, "exec"), namespace)     # the base commit's own file, as material under review
    return SimpleNamespace(**namespace)


@pytest.fixture(scope="module")
def base():
    return _module("src/g6/harness/workflow/typed_schema.py")


def _fixture():
    spec = importlib.util.spec_from_file_location("_review_w2a_fixture2", TREE / "tests/workflow/w5_contract_fixture.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sample(registry, kind, *, optional):
    def value(spec):
        spec = spec.removesuffix("?")
        return {"H": "a" * 64, "U": 1, "N": 0.5, "P": 0.5, "B": False, "H[]": ["a" * 64], "1": 1}.get(
            spec, spec[2:-1].split(",")[0])
    return {key: value(spec) for key, spec in registry[kind].items() if optional or not spec.endswith("?")}


# ---------------------------------------------------------------- the registry change

def test_control_registry_change_is_add_only_and_exactly_the_briefed_additions(base):
    # LEAD NOTE 2026-12-18 group B review folders: w2b adds question_dispatch_cancelled.
    assert len(base.REGISTRY) == 62 and len(head.REGISTRY) == 64
    assert set(head.REGISTRY) - set(base.REGISTRY) == {"self_view", "question_dispatch_cancelled"}
    assert dict(head.REGISTRY["self_view"]) == {**dict(head.COMMON), **SELF_VIEW}
    assert dict(head.COMMON) == dict(base.COMMON)
    for kind, fields in base.REGISTRY.items():
        now = head.REGISTRY[kind]
        assert {key: now[key] for key in fields} == dict(fields), kind                  # nothing renamed or retyped
        assert [key for key in now if key in fields] == list(fields), kind             # old fields keep their order
        assert {key: now[key] for key in now if key not in fields} == BRIEFED.get(kind, {}), kind


def test_control_base_and_head_give_the_same_answer_for_every_base_shaped_event(base):
    """Accepted before stays accepted; refused before stays refused, unless the data uses a briefed new field."""
    bad_values = (None, "planted prose", "/abs/path", 5, -1, True, 1.5, [], {}, "A" * 64, "a" * 63, 2 ** 53, float("nan"))
    compared = 0
    for kind in base.REGISTRY:
        for optional in (False, True):
            good = _sample(base.REGISTRY, kind, optional=optional)
            assert base.validate(kind, good) == head.validate(kind, good) == ()
            assert [name for name in head.missing_fields(kind, good) if name in base.REGISTRY[kind]] == list(
                base.missing_fields(kind, good))
            for key in good:
                without = {k: v for k, v in good.items() if k != key}
                assert base.validate(kind, without) == head.validate(kind, without), (kind, key)
                for bad in bad_values:
                    assert base.validate(kind, {**good, key: bad}) == head.validate(kind, {**good, key: bad}), (kind, key)
                    compared += 1
            for extra in ("text", "path", "summary_sha256", "point", "view_sha256", "score", "self_view_event"):
                if extra in head.REGISTRY[kind]:
                    continue
                assert base.validate(kind, {**good, extra: "a" * 64}) == head.validate(kind, {**good, extra: "a" * 64}) \
                    == ("unknown_key",), (kind, extra)
    assert compared > 10_000
    assert base.validate("self_view", {}) == ("unknown_kind",)


def test_control_new_fields_are_optional_typed_and_refuse_text():
    for kind, extra in BRIEFED.items():
        good = _sample(head.REGISTRY, kind, optional=False)
        assert not set(extra) & set(good) and head.validate(kind, good) == ()
        assert set(extra) <= set(head.missing_fields(kind, good))
        assert head.validate(kind, {**good, "self_view_event": "a" * 64}) == ()
        for bad in (None, "", "prose", "a" * 63, 5, ["a" * 64]):
            assert head.validate(kind, {**good, "self_view_event": bad}) == ("field_type",)
    good = _sample(head.REGISTRY, "composition_selected", optional=False)
    for score in (0, 3, 0.0, 0.25, 2 ** 53 - 1):
        assert head.validate("composition_selected", {**good, "score": score}) == ()
    for bad in (-1, -0.0, True, float("nan"), float("inf"), "0.5", None):
        assert head.validate("composition_selected", {**good, "score": bad}) == ("field_type",)
    view = _sample(head.REGISTRY, "self_view", optional=False)
    assert "summary_sha256" not in view and head.validate("self_view", view) == ()
    for key in view:
        if key not in ("w_version",):
            assert head.validate("self_view", {k: v for k, v in view.items() if k != key}) == ("required_key",)
    assert head.validate("self_view", {**view, "sources": ["a" * 64] * 51}) == ("item_limit",)
    assert head.validate("self_view", {**view, "sources": ["/secret/path"]}) == ("field_type",)
    assert head.validate("self_view", {**view, "summary": "text"}) == ("unknown_key",)


def test_control_fixture_keeps_every_base_row_verbatim_and_adds_one():
    old = _module("tests/workflow/w5_contract_fixture.py")
    new = _fixture()
    assert list(old.TABLES) == list(new.TABLES) and old.COMMON == new.COMMON
    added = []
    for table in old.TABLES:
        before, after = old.TABLES[table].strip().splitlines(), new.TABLES[table].strip().splitlines()
        assert [row for row in after if row in before] == before, table
        added += [row for row in after if row not in before]
    # LEAD NOTE 2026-12-18 group B review folders: include w2b's compensating record.
    assert len(added) == 2
    assert {row.split("|", 1)[0] for row in added} == {"self_view", "question_dispatch_cancelled"}
    assert dict(head.REGISTRY["self_view"]) == new.EXPECTED["self_view"]


# ---------------------------------------------------------------- R1: the contract's list of kinds

def _listed(text):
    rows = [line for line in text.splitlines() if line.startswith("| ") and not line.startswith("| Owning")
            and not line.startswith("| Type") and "Accepted value" not in line]
    kinds = []
    for line in rows:
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) == 2 and cells[0] in ("Execution", "Intent and control", "Retained learning",
                                            "Protection and activation", "Record"):
            kinds += [name.strip() for name in cells[1].split(",")]
    return kinds


def test_finding_r1_contract_says_63_kinds_and_its_list_of_registered_kinds_has_62():
    """workflow_typed_contract.md: 'REGISTRY is the single executable field catalogue: 63 closed kinds. ... These
    kinds are registered:' followed by a table. Only the number was changed; the table still omits `self_view`."""
    text = (TREE / "docs/product_global_specs/workflow_typed_contract.md").read_text(encoding="utf-8")
    assert sorted(_listed(text)) == sorted(head.REGISTRY)


def test_control_r1_the_count_is_right_and_the_base_document_listed_every_base_kind(base):
    text = (TREE / "docs/product_global_specs/workflow_typed_contract.md").read_text(encoding="utf-8")
    stated = int(re.search(r"field catalogue: (\d+) closed kinds", text).group(1))
    # LEAD NOTE 2026-12-18 group B review folders: the merged catalogue has 64 kinds.
    assert stated == len(head.REGISTRY) == 64
    assert set(_listed(text)) <= set(head.REGISTRY) and len(_listed(text)) == len(set(_listed(text)))
    before = _show("docs/product_global_specs/workflow_typed_contract.md")
    assert sorted(_listed(before)) == sorted(base.REGISTRY)
    assert int(re.search(r"field catalogue: (\d+) closed kinds", before).group(1)) == 62


# ---------------------------------------------------------------- a real record in a temporary home

PROJECT = hashlib.sha256(b"review w2a project").hexdigest()
TASK = hashlib.sha256(b"review w2a task").hexdigest()
SESSION, OTHER_SESSION = "c" * 64, "9" * 64


@pytest.fixture
def record(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6-home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    from g6.harness.workflow.record import ProjectRecord
    one = ProjectRecord(PROJECT)
    assert str(tmp_path) in str(one.root)
    return one


def _boundary(record, run, session=SESSION):
    from g6.harness.workflow_boundary import EventBoundary
    return EventBoundary(record, TASK, run, session, "repair")


def test_control_an_event_stored_by_the_base_writer_reads_and_retries_at_head(record, base, monkeypatch):
    from g6.harness.workflow import typed_writer
    run = record.start_run(TASK, "loop_session", "review-session", baseline_sha256="")
    data = dict(mode="slow", router_kind="cold_rule", risk="unknown", novelty="unknown", competence_event="d" * 64,
                choice_reason="risk")
    old_missing = ("invocation_id", "elapsed_ms", "policy_sha256")
    with monkeypatch.context() as patch:
        patch.setattr(typed_writer, "schema", base)         # the writer as it was at the base commit
        first = typed_writer.append_typed(record, TASK, run, "mode_selected", session_id=SESSION, phase="repair",
                                          data=data, occurrence_id="e" * 64)
    assert (first.status, first.missing) == ("written", old_missing)
    stored = record.events(task=TASK, run=run)[-1]          # read with the head registry
    assert stored.kind == "mode_selected" and stored.missing == old_missing and "self_view_event" not in stored.data
    retry = typed_writer.append_typed(record, TASK, run, "mode_selected", session_id=SESSION, phase="repair",
                                      data=data, occurrence_id="e" * 64)
    assert (retry.status, retry.event_id, retry.seq, retry.missing) == ("duplicate", first.event_id, first.seq, old_missing)
    fresh = typed_writer.append_typed(record, TASK, run, "mode_selected", session_id=SESSION, phase="repair", data=data)
    assert fresh.status == "written" and fresh.missing == ("invocation_id", "elapsed_ms", "self_view_event", "policy_sha256")
    assert len(record.run_chain(TASK, run).entries()) == 3


def test_control_each_writer_stores_exactly_one_event_and_the_view_reads_the_real_record(record, monkeypatch):
    from g6.harness import control_data as cd
    from g6.harness import self_view as sv
    run = record.start_run(TASK, "loop_session", "review-session", baseline_sha256="")
    boundary = _boundary(record, run)

    def stored():
        return record.events(task=TASK, run=run)

    def one_more(action):
        before = len(record.run_chain(TASK, run).entries())
        result = action()
        assert len(record.run_chain(TASK, run).entries()) == before + 1
        assert result.status == "written" and result.event_id == stored()[-1].event_id
        return result

    first = sv.self_view(stored(), clock=time.monotonic)
    assert first.status == "partial" and first.events_read == 1 and first.not_observed == sv.INVENTORIES
    text = sv.summary(first)
    shown = one_more(lambda: sv.write(boundary, first, point="prompt", delivered="prompt_context", summary=text))
    event = stored()[-1]
    assert event.kind == "self_view" and event.data["view_sha256"] == first.view_sha256
    assert event.data["summary_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert event.data["summary_chars"] == len(text) and event.data["sources"] == []

    cell = cd.feature_cell("python", "function", "yes", cd.risk("rename a helper"), 1)
    competence = one_more(lambda: cd.write_competence(boundary, cell, cd.read_registry()))
    assert competence.missing == ("invocation_id", "elapsed_ms", "registry_sha256", "registry_cell_sha256")
    mode = one_more(lambda: cd.write_mode(boundary, cd.risk("rename a helper"), "unknown", False,
                                          competence_event=competence.event_id, self_view_event=shown.event_id))
    assert stored()[-1].data["self_view_event"] == shown.event_id
    assert (stored()[-1].data["mode"], stored()[-1].data["choice_reason"], stored()[-1].data["router_kind"]) == (
        "slow", "novelty", "cold_rule")
    confidence = one_more(lambda: cd.write_confidence(boundary, "none", "repair", "codex", "a" * 64,
                                                      cd.read_confidence_table()))
    assert stored()[-1].data["available"] is False and "confidence_correct" not in stored()[-1].data
    assert {"confidence_correct", "outcome_hit_rate", "table_sha256"} <= set(confidence.missing)

    # A reference that names no self_view event of this run is left out; the mode is still written.
    one_more(lambda: cd.write_mode(boundary, "low", "seen", False, competence_event=competence.event_id,
                                   self_view_event="f" * 64))
    # LEAD NOTE 2026-11-30 (R-C6, D-6): the route is computed from the competence result. The word "seen" is not
    # one, and this run's competence event says `unknown`, so the mode stored is slow.
    assert "self_view_event" not in stored()[-1].data and stored()[-1].data["mode"] == "slow"
    one_more(lambda: cd.write_mode(boundary, "low", "seen", False, competence_event=competence.event_id,
                                   self_view_event=competence.event_id))        # an event of another kind
    assert "self_view_event" not in stored()[-1].data

    second = sv.self_view(stored(), clock=time.monotonic)
    # LEAD NOTE 2026-12-11 (w2b-p2-fu4 r1): L4 leaves mode unknown without an effective review meter.
    assert second.status == "partial" and second.mode == "unknown" and second.outside_scope == "unknown"
    assert "control" not in second.not_observed and second.events_read == 7
    assert set(second.sources) <= {one.event_id for one in stored()} and mode.event_id not in second.sources
    assert second.canonical_bytes == sv.self_view(stored(), clock=lambda: 0.0).canonical_bytes

    # A refused write is reported as refused and stores nothing.
    before = len(record.run_chain(TASK, run).entries())
    refused = cd.write_mode(boundary, "R3", "seen", False, competence_event=competence.event_id)
    assert refused.status == "missing" and refused.missing == ("field_type",)
    refused = sv.write(boundary, second, point="elsewhere", delivered="none", summary=None)
    assert refused.status == "missing" and refused.missing == ("field_type",)
    assert len(record.run_chain(TASK, run).entries()) == before

    # A self_view event of another session in the same run is not linked.
    other = sv.write(_boundary(record, run, OTHER_SESSION), second, point="stop", delivered="none", summary=None)
    assert other.status == "written"
    one_more(lambda: cd.write_mode(boundary, "low", "seen", False, competence_event=competence.event_id,
                                   self_view_event=other.event_id))
    assert "self_view_event" not in stored()[-1].data
    assert sv.self_view(stored(), clock=time.monotonic).status == "unavailable"     # two sessions in one sequence

    # With the record off nothing is written and nothing raises.
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    before = len(record.run_chain(TASK, run).entries())
    assert cd.write_competence(boundary, cell, None).status == "off"
    assert cd.write_mode(boundary, "low", "seen", False, competence_event=competence.event_id,
                         self_view_event=shown.event_id).status == "off"
    assert cd.write_confidence(boundary, "none", "repair", "codex", "a" * 64, None).status == "off"
    assert sv.write(boundary, second, point="stop", delivered="none", summary=None).status == "off"
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    assert len(record.run_chain(TASK, run).entries()) == before


def test_finding_c6_a_fast_route_is_stored_beside_a_competence_event_whose_reason_is_unknown(record):
    """Contract: 'Unknown/novel competence routes slow through novelty unknown/unseen.' No code derives novelty
    from competence: write_mode takes novelty from its caller and only the ID of the competence event. A caller
    that passes novelty='seen' gets a stored fast route that cites a competence event with reason=unknown
    (the registry ships empty, so every installation is in that state)."""
    from g6.harness import control_data as cd
    run = record.start_run(TASK, "loop_session", "review-session", baseline_sha256="")
    boundary = _boundary(record, run)
    cell = cd.feature_cell("python", "function", "yes", "low", 1)
    competence = cd.write_competence(boundary, cell, cd.read_registry())
    assert competence.status == "written" and record.events(task=TASK, run=run)[-1].data["reason"] == "unknown"
    assert cd.write_mode(boundary, "low", "seen", False, competence_event=competence.event_id).status == "written"
    stored = record.events(task=TASK, run=run)[-1]
    assert stored.data["competence_event"] == competence.event_id
    assert stored.data["mode"] == "slow"


def test_control_c6_unknown_or_unseen_novelty_is_stored_slow(record):
    from g6.harness import control_data as cd
    run = record.start_run(TASK, "loop_session", "review-session", baseline_sha256="")
    boundary = _boundary(record, run)
    competence = cd.write_competence(boundary, cd.feature_cell("python", "function", "yes", "low", 1), cd.read_registry())
    # LEAD NOTE 2026-11-30 (R-C6, D-6, D-20): write_mode takes the competence result where it took the novelty
    # word, so the two cases are built as results: the shipped empty registry, and a registry without this cell.
    cell = cd.feature_cell("python", "function", "yes", "low", 1)
    other = cd.feature_cell("python", "method", "yes", "low", 1)
    without = dict(version=1, schema_sha256=cd.SCHEMA_SHA256, cells=[
        dict(scope_id=other[0], schema_sha256=cd.SCHEMA_SHA256, n=20, correct=18)])
    for registry, novelty in ((cd.read_registry(), "unknown"), (without, "unseen")):
        known = cd.competence(cell, registry)
        assert cd.write_mode(boundary, "low", known, False, competence_event=competence.event_id).status == "written"
        stored = record.events(task=TASK, run=run)[-1]
        assert (stored.data["mode"], stored.data["choice_reason"], stored.data["novelty"]) == ("slow", "novelty", novelty)


def _diagnosed(record, *, second_run):
    """diagnose's own writers. With `second_run`, a new run of the task starts between the predictions and the
    reassessment, as when a second session or a review job begins."""
    from g6.harness.workflow.diagnose import RULES, Explanation, reassess, record_predictions
    from g6.harness.workflow.record import Event, event_id, workflow_source
    first = record.start_run(TASK, "loop_session", "session-one", baseline_sha256="", at="2026-11-30T00:00:00Z")
    rule = next(one for one in RULES if one.name == "accepted_check_blocks")
    hypothesis = SimpleNamespace(id="b" * 32, why_code=rule.name, check=rule.check, explanations=tuple(
        Explanation(f"{n:016x}", code, expected) for n, (code, expected) in enumerate(rule.explanations)))
    assert record_predictions(record, TASK, hypothesis, at="2026-11-30T00:00:01Z")
    latest = first
    if second_run:
        latest = record.start_run(TASK, "loop_session", "session-two", baseline_sha256="", at="2026-11-30T00:00:02Z")
        assert latest != first
    check = Event(project=PROJECT, task=TASK, run=latest, kind="check_observed", at="2026-11-30T00:00:03Z",
                  event_id=event_id(latest, "check_observed", "one"), provenance="rule_derived",
                  sources=(workflow_source(PROJECT),), baseline_sha256="", artifact_sha256="",
                  data={"hypothesis": "b" * 32, "observable": rule.check["observable"], "result": "fails"})
    assert record.append(check)
    assert reassess(record, TASK, hypothesis.id, [check], at="2026-11-30T00:00:04Z") == "revised"
    return first, latest


def test_finding_s2_real_record_a_failed_prediction_reads_as_zero_in_the_run_that_holds_its_reassessment(record):
    """Same defect as the in-memory S2 test, reproduced with diagnose's writers on a real record: the predictions
    are in the task's first run, `reassess` (which reads every run of the task) writes `revised` to the latest
    run, and the view of that run says 'Predictions 0; ... failed 0' with both inventories observed."""
    from g6.harness import self_view as sv
    first, latest = _diagnosed(record, second_run=True)
    kinds = [one.kind for one in record.events(task=TASK, run=latest)]
    assert kinds == ["run_started", "check_observed", "hypothesis_reassessed"]
    got = sv.self_view(record.events(task=TASK, run=latest), clock=time.monotonic)
    assert "predictions" in got.not_observed or got.predictions.failed != 0


def test_control_s2_real_record_one_run_counts_the_failed_prediction(record):
    from g6.harness import self_view as sv
    first, latest = _diagnosed(record, second_run=False)
    assert first == latest
    events = record.events(task=TASK, run=first)
    got = sv.self_view(events, clock=time.monotonic)
    # LEAD NOTE 2026-11-30 (R-S1, D-3): the view carries the full unrechecked count beside the capped id list.
    assert got.predictions == sv.Predictions(1, 1, 1, (events[1].event_id,), 1)
    assert got.hypotheses == sv.Hypotheses(1, 0)
    assert "Predictions 1; checked 1; failed 1; unrechecked 1." in sv.summary(got)


def test_control_view_over_diagnose_rows_in_a_real_record(record):
    """diagnose's own writers on a real record: the legacy rows and typed rows are read from one run."""
    from g6.harness import self_view as sv
    from g6.harness.workflow.diagnose import RULES, Explanation, reassess, record_predictions
    from g6.harness.workflow.record import Event, event_id, workflow_source
    run = record.start_run(TASK, "loop_session", "review-session", baseline_sha256="", at="2026-11-30T00:00:00Z")
    rule = next(one for one in RULES if one.name == "accepted_check_blocks")
    hypothesis = SimpleNamespace(id="b" * 32, why_code=rule.name, check=rule.check, explanations=tuple(
        Explanation(f"{n:016x}", code, expected) for n, (code, expected) in enumerate(rule.explanations)))
    assert record_predictions(record, TASK, hypothesis, at="2026-11-30T00:00:01Z")
    check = Event(project=PROJECT, task=TASK, run=run, kind="check_observed", at="2026-11-30T00:00:02Z",
                  event_id=event_id(run, "check_observed", "one"), provenance="rule_derived",
                  sources=(workflow_source(PROJECT),), baseline_sha256="", artifact_sha256="",
                  data={"hypothesis": "b" * 32, "observable": rule.check["observable"], "result": "fails"})
    assert record.append(check)
    assert reassess(record, TASK, hypothesis.id, [check], at="2026-11-30T00:00:03Z") == "revised"
    events = record.events(task=TASK, run=run)
    got = sv.self_view(events, clock=time.monotonic)
    # LEAD NOTE 2026-11-30 (R-S1, D-3): the view carries the full unrechecked count beside the capped id list.
    assert got.predictions == sv.Predictions(1, 1, 1, (events[1].event_id,), 1)
    assert got.hypotheses == sv.Hypotheses(1, 0)
    typed = _boundary(record, run).write("check_observed", dict(
        hypothesis=hashlib.sha256(("b" * 32).encode()).hexdigest(), observable="accepted_check_at_base_commit",
        result="passes"))
    assert typed.status == "written"
    again = sv.self_view(record.events(task=TASK, run=run), clock=time.monotonic)
    assert again.predictions == sv.Predictions(1, 1, 1, (), 0) and typed.event_id not in again.predictions.failed_not_rechecked
