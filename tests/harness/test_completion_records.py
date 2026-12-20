# SPDX-License-Identifier: Apache-2.0
"""The completion loop's typed records (``g6.harness.completion_records``): what reads as a run's state or a session's
task, and what is an explicit error (deferral 8; port of wire-typed-fu-4)."""
from __future__ import annotations

import json

import pytest

from g6.harness import completion_records as records

SETTLED = {"done": True, "code": "", "ending": "clean",
           "reviews": [{"verdict": "none", "file": "test_critic.py", "patch": "p", "results": {}}]}


def body(value) -> bytes:
    return json.dumps(value).encode("utf-8")


def test_a_settled_run_reads_as_written_and_writes_the_same_bytes():
    state = records.read_state(body(SETTLED))
    assert records.readable(state) and state == SETTLED
    assert records.encode_state(state) == body(SETTLED)


def test_a_field_g6_does_not_know_is_kept():
    later = {**SETTLED, "a_later_field": {"anything": [1, 2]}}
    assert records.read_state(body(later)) == later


@pytest.mark.parametrize("change, where", [
    (lambda s: s.pop("code"), "state.code"),
    (lambda s: s.update(code="not a code"), "state.code"),
    (lambda s: s.update(requests_sent=-1), "state.requests_sent"),
    (lambda s: s.update(requests_sent=True), "state.requests_sent"),
    (lambda s: s.update(rounds=[{"failing": ["x"], "text": "t"}]), "state.rounds[0].tree"),
    (lambda s: s.update(sets={"scout": {"where": "w", "left_out": "", "at_base": None}}), "state.sets[0].at_base"),
    (lambda s: s.update(sets={"scout": {"where": "w", "left_out": "", "at_base": {
        "exit": 0, "results": {}, "texts": {}, "extra": 1}}}), "state.sets[0].at_base"),
])
def test_a_record_out_of_its_shape_names_the_field_and_is_refused(change, where):
    state = json.loads(body(SETTLED))
    change(state)
    with pytest.raises(records.RecordError) as refused:
        records.read_state(body(state))
    assert refused.value.where == where
    with pytest.raises(records.RecordError):
        records.encode_state(state)


def test_a_review_without_its_patch_reads_as_retained_but_is_never_written():
    # restated (lead ruling, 0.5.1): P2 keeps 0.4.0 retained reviews (no patch field) readable from disk, while a
    # new save still refuses the review that lacks its patch and names the field.
    state = json.loads(body(SETTLED))
    state["reviews"][0].pop("patch")
    loaded = records.read_state(body(state))
    assert records.readable(loaded) and loaded == state and "patch" not in loaded["reviews"][0]
    with pytest.raises(records.RecordError) as refused:
        records.encode_state(state)
    assert refused.value.where == "state.reviews[0].patch"
    with pytest.raises(records.RecordError) as refused:
        records.encode_state(loaded)
    assert refused.value.where == "state.reviews[0].patch"


def test_a_scout_sets_run_at_the_base_is_in_its_shape_as_the_loop_writes_it():
    # 0.5.0 integration: the parsers lane gave ProbeRun two fields (kinds, assertions) after this shape was cut; the loop
    # keeps a set's base run as asdict(ProbeRun), so its record must still read back, and an unknown field still not.
    from dataclasses import asdict

    from g6.harness.completion_loop import ProbeRun

    run = asdict(ProbeRun(1, {"t::test_a": "failed"}, {"t::test_a": "AssertionError"}, "tail", "confined",
                          {"t::test_a": "AssertionError"}, {"t::test_a": True}))
    state = {**SETTLED, "sets": {"scout": {"where": "w", "left_out": "", "at_base": run}}}
    assert records.read_state(records.encode_state(state)) == json.loads(body(state))
    for name, wrong in (("kinds", {"t::test_a": 1}), ("assertions", {"t::test_a": "yes"}), ("kinds", [])):
        bad = {**SETTLED, "sets": {"scout": {"where": "w", "left_out": "", "at_base": {**run, name: wrong}}}}
        with pytest.raises(records.RecordError) as refused:
            records.read_state(body(bad))
        assert refused.value.where.startswith("state.sets[0].at_base")


def test_the_error_names_entries_by_position_never_by_their_key():
    state = {**SETTLED, "ran": {"PRIVATE_LABEL": "three"}}
    with pytest.raises(records.RecordError) as refused:
        records.read_state(body(state))
    assert refused.value.where == "state.ran[0]" and "PRIVATE_LABEL" not in str(refused.value)


def test_a_key_given_twice_is_refused():
    with pytest.raises(records.RecordError, match="does not decode"):
        records.read_state(b'{"code": "G6_E_NO_CLEAN_REVIEW", "code": ""}')


def test_the_stand_in_for_an_unreadable_record_is_no_clean_review_and_is_never_written():
    state = records.unreadable("why", {"source_id": "unknown"})
    assert not records.readable(state)
    assert (state["done"], state["code"], state["ending"]) == (True, records.NO_CLEAN_REVIEW, "untested")
    with pytest.raises(records.RecordError):
        records.encode_state(state)


@pytest.mark.parametrize("value, count", [({}, None), ({"requests_sent": 2}, 2), ({"requests_sent": "2"}, None),
                                          ({"requests_sent": True}, None), ({"requests_sent": -1}, None)])
def test_a_request_count_is_an_int_or_unknown(value, count):
    assert records.requests_sent(value) == count


def test_a_task_binding_is_read_in_its_shape():
    asked = {"repo": "r", "task": "t", "base": "b"}
    assert records.read_task(body(asked), exact=True) == asked
    assert records.read_task(body({**asked, "run": 2}), exact=False) == {**asked, "run": 2}
    for wrong, exact in (({**asked, "run": 2}, True), ({**asked, "repo": 1}, False), ({"repo": "r", "task": "t"}, False),
                         ({**asked, "run": -1}, False), ({**asked, "run": "2"}, False)):
        with pytest.raises(records.RecordError):
            records.read_task(body(wrong), exact=exact)
