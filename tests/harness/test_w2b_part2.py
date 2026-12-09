# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""The trained route consumer (W2b part 2; W2 step 6, W3 step 10 and its learned-mode row). At the Stop review's
opening, a frozen routing policy chooses the review's mode only when its admission passes for this session and it is
current; any other case keeps the cold rule, and the reply says which route ran and why. The policy and the admission
here are the test's own stand-ins: neither is shipped, and by default nothing is read."""
from __future__ import annotations

import hashlib
import json

import pytest

from g6.harness import control, control_data, session_frame, signal_admission, trained_route
from tests.harness.test_control_data import scope_table
from tests.harness.test_control_review import ARTIFACT, CELL, TASK, assessed, events, of, rig, whole_review  # noqa: F401

D = "d" * 64


def variant(mode, *, eligible=True, cost=1.0, ident=None):
    return {"variant_sha256": ident or hashlib.sha256(mode.encode()).hexdigest(), "mode": mode, "eligible": eligible,
            "cost": cost}


def cell_id(**changes):
    return control_data.feature_cell(**{**CELL, **changes})


def policy(variants, *, scope_id=None, **changes):
    found = {"version": 1, "objective": "cost_subject_to_catch_and_acceptance",
             "schema_sha256": control_data.SCHEMA_SHA256, "candidate_sha256": control.CANDIDATE, "family": "codex",
             "dataset_sha256": D, "policy_version": 3, "trials": 40,
             "cells": [{"scope_id": scope_id or cell_id()[0], "variants": variants}]}
    found.update(changes)
    return found


def admission(digest, **changes):
    found = dict(admitted=True, reason="pass", signal="mode_policy", class_id="1" * 64, candidate_sha256=control.CANDIDATE,
                 family="codex", policy_sha256=digest, dataset_sha256=D, calibration_sha256="5" * 64,
                 n_correct=200, false_declines=0)
    found.update(changes)
    return signal_admission.Admission(**found)


@pytest.fixture
def mounted(rig, monkeypatch, tmp_path):
    """The rig with a measured cell, and a way to mount a policy file and its admission."""
    monkeypatch.delenv("G6_LEARNED_ROUTER", raising=False)
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(cell_id()))
    path = tmp_path / "routing_policy.json"

    def mount(found=None, *, raw=None, admit=True, **changes):
        data = raw if raw is not None else json.dumps(found).encode("utf-8")
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        monkeypatch.setattr(trained_route, "source", lambda: path)
        held = admission(digest, **changes) if admit else None
        monkeypatch.setattr(control, "admission", lambda signal: held if signal == "mode_policy" else None)
        return digest

    def review(outcome="supported_within_scope"):
        """A Stop's review: the mode at its opening, then the additive fields its reply gains."""
        found = assessed(outcome)
        with session_frame.use(rig.frame), control.reviewing("stop", rig.root, "HEAD", TASK) as scope:
            mode = scope.mode
            found.update(control.review_observed(found, "", ARTIFACT))
            found.update(trained_route.reply_fields())
        return mode, found, events(rig.frame)

    rig.mount, rig.opened, rig.path = mount, review, path
    return rig


def test_by_default_nothing_is_read_and_the_cold_rule_routes_as_before(mounted):
    assert trained_route.source() is None
    mode, found, held = mounted.opened()
    assert mode == "fast" and "mode_route" not in found                   # measured cell, medium risk: cold fast
    (selected,) = of(held, "mode_selected")
    assert selected.data["router_kind"] == "cold_rule" and "policy_sha256" not in selected.data
    assert not of(held, "routing_policy") and not of(held, "signal_calibration")


def test_an_admitted_current_policy_routes_the_review_and_the_reply_says_so(mounted):
    digest = mounted.mount(policy([variant("fast", eligible=False, cost=1.0), variant("slow", cost=4.0)]))
    mode, found, held = mounted.opened()
    assert mode == "slow"                                                  # the cold rule would have said fast
    assert found["mode_route"] == {"router": "trained", "mode": "slow", "reason": "measured_cost",
                                   "policy_sha256": digest}
    (selected,) = of(held, "mode_selected")
    assert (selected.data["router_kind"], selected.data["choice_reason"], selected.data["policy_sha256"],
            selected.data["mode"]) == ("trained", "measured_cost", digest, "slow")
    (calibration,) = of(held, "signal_calibration")
    (routing,) = of(held, "routing_policy")
    (invoked,) = of(held, "review_invoked")
    assert calibration.data["signal"] == "mode_policy" and calibration.data["policy_sha256"] == digest
    assert (routing.data["status"], routing.data["policy_sha256"], routing.data["dataset_sha256"],
            routing.data["version"], routing.data["trials"]) == ("used", digest, D, 3, 40)
    seqs = [e.data["seq"] for e in (calibration, routing, selected, invoked)]
    assert seqs == sorted(seqs)                       # the admission, then the policy, then the mode, then the review
    assert invoked.data["mode_event"] == selected.event_id


def test_a_trained_route_may_lower_effort_where_the_policy_measured_it(mounted, monkeypatch):
    monkeypatch.setattr(control, "cell_inputs", lambda root, base, task: dict(CELL, risk="high"))
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: scope_table(cell_id(risk="high")))
    mounted.mount(policy([variant("slow", cost=4.0), variant("fast", cost=1.0)], scope_id=cell_id(risk="high")[0]))
    mode, found, _ = mounted.opened()
    assert mode == "fast" and found["mode_route"]["router"] == "trained"   # the cold rule says slow for high risk


def test_equal_costs_choose_fast_then_the_lower_variant_digest(mounted):
    mounted.mount(policy([variant("slow", cost=2.0, ident="0" * 64), variant("fast", cost=2.0, ident="f" * 64)]))
    assert mounted.opened()[0] == "fast"


def test_equal_costs_and_modes_choose_the_lower_variant_digest(mounted):
    chosen = policy([variant("slow", cost=2.0, ident="b" * 64), variant("slow", cost=2.0, ident="a" * 64)])
    mounted.mount(chosen)
    mode, found, _ = mounted.opened()
    assert mode == "slow" and found["mode_route"]["reason"] == "measured_cost"


@pytest.mark.parametrize("case, reason, status", [
    ("unadmitted", "not_admitted", "rejected"),
    ("other_family", "not_admitted", "rejected"),
    ("admission_for_other_bytes", "not_recorded", "rejected"),
    ("admission_for_other_dataset", "stale", "rejected"),
    ("other_candidate", "stale", "rejected"),
    ("other_schema", "stale", "rejected"),
    ("policy_for_other_family", "stale", "rejected"),
    ("cell_not_in_policy", "not_in_policy", "admitted"),
    ("no_eligible_variant", "no_eligible_variant", "admitted"),
])
def test_an_unadmitted_stale_or_inapplicable_policy_keeps_the_cold_rule(mounted, case, reason, status):
    variants = [variant("fast", eligible=False), variant("slow", cost=4.0)]   # would route slow if it applied
    found = policy(variants)
    admit, changes = True, {}
    if case == "unadmitted":
        admit = False
    elif case == "other_family":
        changes = {"family": "claude"}
    elif case == "admission_for_other_bytes":
        changes = {"policy_sha256": "9" * 64}
    elif case == "admission_for_other_dataset":
        changes = {"dataset_sha256": "8" * 64}
    elif case == "other_candidate":
        found["candidate_sha256"] = "7" * 64
    elif case == "other_schema":
        found["schema_sha256"] = "6" * 64
    elif case == "policy_for_other_family":
        found["family"] = "claude"
    elif case == "cell_not_in_policy":
        found["cells"][0]["scope_id"] = "4" * 64
    elif case == "no_eligible_variant":
        found["cells"][0]["variants"] = [variant("slow", eligible=False)]
    mounted.mount(found, admit=admit, **changes)
    mode, reply, held = mounted.opened()
    assert mode == "fast"                                                   # the cold rule's word for this cell
    assert reply["mode_route"] == {"router": "cold_rule", "mode": "fast", "reason": reason}
    (selected,) = of(held, "mode_selected")
    assert selected.data["router_kind"] == "cold_rule" and "policy_sha256" not in selected.data
    (routing,) = of(held, "routing_policy")
    assert routing.data["status"] == status


def test_a_novel_cell_stays_slow_whatever_the_policy_says(mounted, monkeypatch):
    monkeypatch.setattr(control_data, "read_registry", lambda path=None: {"version": 1, "schema_sha256":
                                                                        control_data.SCHEMA_SHA256, "cells": []})
    mounted.mount(policy([variant("fast", cost=1.0)]))
    mode, found, held = mounted.opened()
    assert mode == "slow" and found["mode_route"] == {"router": "cold_rule", "mode": "slow", "reason": "novel_cell"}
    (selected,) = of(held, "mode_selected")
    assert (selected.data["router_kind"], selected.data["choice_reason"]) == ("cold_rule", "novelty")
    assert of(held, "routing_policy")[0].data["status"] == "admitted"


@pytest.mark.parametrize("case, reason", [
    ("missing", "missing"), ("duplicate_key", "unreadable"), ("nonfinite", "unreadable"), ("too_large", "unreadable"),
    ("not_json", "unreadable"), ("extra_key", "invalid"), ("bad_mode", "invalid"), ("duplicate_cell", "invalid"),
])
def test_a_missing_unreadable_or_malformed_policy_keeps_the_cold_rule(mounted, case, reason):
    good = policy([variant("slow", cost=1.0)])
    raw = None
    if case == "duplicate_key":
        raw = b'{"version": 1, "version": 1}'
    elif case == "nonfinite":
        raw = json.dumps(good).replace('"trials": 40', '"trials": NaN').encode()
    elif case == "too_large":
        raw = b" " * (trained_route.MAX_POLICY_BYTES + 1)
    elif case == "not_json":
        raw = b"\xff\xfe not json"
    elif case == "extra_key":
        good["note"] = "x"
    elif case == "bad_mode":
        good["cells"][0]["variants"][0]["mode"] = "medium"
    elif case == "duplicate_cell":
        good["cells"].append(dict(good["cells"][0]))
    mounted.mount(good, raw=raw)
    if case == "missing":
        mounted.path.unlink()
    mode, found, held = mounted.opened()
    assert mode == "fast" and found["mode_route"] == {"router": "cold_rule", "mode": "fast", "reason": reason}
    assert of(held, "mode_selected")[0].data["router_kind"] == "cold_rule"
    assert not of(held, "routing_policy") and not of(held, "signal_calibration")


@pytest.mark.parametrize("tick", [float("nan"), float("inf"), 5.0])
def test_a_late_or_unreadable_clock_reads_no_policy(mounted, tick):
    mounted.mount(policy([variant("slow", cost=1.0)]))
    times = iter([0.0, tick])
    assert trained_route.read(mounted.path, clock=lambda: next(times))[1:] == (None, "deadline" if tick == 5.0 else "unreadable")  # LEAD RULING 2026-12-09 (w2b-p2-fu r1): a finite read timeout is deadline


def test_the_off_switch_reads_nothing(mounted, monkeypatch):
    mounted.mount(policy([variant("slow", cost=1.0)]))
    monkeypatch.setenv("G6_LEARNED_ROUTER", "off")
    read = []
    monkeypatch.setattr(trained_route, "read", lambda *args, **kwargs: read.append(args))
    mode, found, held = mounted.opened()
    assert read == [] and mode == "fast"
    assert found["mode_route"] == {"router": "cold_rule", "mode": "fast", "reason": "off"}
    assert not of(held, "routing_policy") and not of(held, "signal_calibration")


def test_an_unstored_trained_mode_falls_back_to_the_bounded_slow_review(mounted, monkeypatch):
    mounted.mount(policy([variant("fast", cost=1.0)]))
    original = session_frame.typed_writer.append_typed

    def refused(record, task, run, kind, **kwargs):
        if kind == "mode_selected":
            return session_frame.typed_writer.WriteResult("missing", missing=("append_failed",))
        return original(record, task, run, kind, **kwargs)

    monkeypatch.setattr(session_frame.typed_writer, "append_typed", refused)
    mode, found, held = mounted.opened()
    assert mode == "slow" and not of(held, "review_invoked")
    assert found["mode_route"] == {"router": "cold_rule", "mode": "slow", "reason": "not_recorded"}


@pytest.mark.usefixtures("declared_mcp_grants")
def test_through_the_real_stop_review_the_reply_names_the_trained_route(mounted, whole_review):
    digest = mounted.mount(policy([variant("fast", eligible=False), variant("slow", cost=4.0)]))
    with session_frame.use(mounted.frame), control.reviewing("stop", mounted.root, "HEAD", TASK) as scope:
        reply = whole_review.review()
    assert scope.mode == "slow" and reply["ok"]
    assert reply["assessment"]["mode_route"] == {"router": "trained", "mode": "slow", "reason": "measured_cost",
                                                 "policy_sha256": digest}
    held = events(mounted.frame)
    (selected,) = of(held, "mode_selected")
    assert selected.data["router_kind"] == "trained" and of(held, "routing_policy")[0].data["status"] == "used"


def test_a_later_review_does_not_inherit_an_earlier_route(mounted, monkeypatch):
    mounted.mount(policy([variant("fast", eligible=False), variant("slow", cost=4.0)]))
    assert mounted.opened()[1]["mode_route"]["router"] == "trained"
    monkeypatch.setattr(trained_route, "source", lambda: None)
    mode, found, _ = mounted.opened()
    assert mode == "fast" and "mode_route" not in found
    assert trained_route.reply_fields() == {}                               # outside a review: nothing
