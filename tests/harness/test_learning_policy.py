# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Learning tallies and the fast or slow routing policy (1.0 wave 3, part W3b).

Execution tallies count runs: they are not correctness and not calibration. The policy is untrained until this
release freezes an admitted tuning artifact, and none is frozen here. Same stand-ins as ``test_learning_intake``; no
model is called."""
from __future__ import annotations

import json

import pytest

from g6.cognitive_bridge.metacognition import EvaluatedTrial, ProblemSignature
from g6.core import selector
from g6.core.ledger import digest
from g6.harness import control_data, signal_admission
from g6.harness import review_memory as rm
from tests.harness.test_learning_intake import ADD, CALC, SCALE, check, rig  # noqa: F401

CONTEXT = ProblemSignature("software_engineering", "bug_fix", "patch", 1, 100)


def test_tallies_count_executions_and_never_call_a_pass_correct(rig):
    """W3 test 10. Every tally's source is ``execution``; none is an oracle label, a registry or a confidence."""
    rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale"),
                check("c-add", "test_add_kept.py", ADD, test="test_add")])
    tallies = rig.of("competence_tally")
    assert sorted(t["tally"] for t in tallies) == ["gap", "passed", "reproduced"]
    assert {t["source"] for t in tallies} == {"execution"} and not any("registry_sha256" in t for t in tallies)
    cell = control_data.feature_cell("python", "function", "unknown", control_data.risk("keep scale"), 0)[0]
    assert {t["scope_id"] for t in tallies} == {cell}
    checked = {e.result.event_id for e in rig.events if e.kind == "check_recorded"}
    assert {t["source_event"] for t in tallies} <= checked   # each refers to an execution's own event

    (rig.repo / "calc.py").write_text(CALC, encoding="utf-8", newline="\n")
    rig.review()
    assert [t["tally"] for t in rig.of("competence_tally")][3:] == ["repaired"]

    state = json.loads((rig.tmp / "home" / "evidence" / "index" / "review_memory.json").read_text(encoding="utf-8"))
    assert state["tallies"][cell] == {"attempt": 3, "gap": 1, "passed": 1, "reproduced": 1, "repaired": 1,
                                      "seconds": state["tallies"][cell]["seconds"]}
    # The proxy tallies are no competence registry: handed to the control data as one, they measure nothing.
    whole = control_data.feature_cell("python", "function", "unknown", control_data.risk("keep scale"), 0)
    for registry in (None, state["tallies"], [state["tallies"][cell]], [{"scope_id": cell, **state["tallies"][cell]}]):
        assert control_data.competence(whole, registry) == {"outside_scope": "unknown", "n": 0, "reason": "unknown"}


def test_a_cold_policy_is_untrained_and_says_so(rig):
    """W3 test 10. Reproduced-defect counts are not trials: after any number of them the router is still cold."""
    for _ in range(3):
        rig.review([check("c-scale", "test_scale_kept.py", SCALE, test="test_scale")])
    assert rm.routing_policy() is None
    recorded = rig.of("routing_policy")
    assert len(recorded) == 3
    assert {(e["status"], e["trials"], e["version"], e["objective"]) for e in recorded} == {
        ("untrained", 0, 0, "cost_subject_to_catch_and_acceptance")}
    assert not any("gate_event" in e for e in recorded)


def trials(admitted=True):
    # LEAD NOTE 2026-12-09 (w3b repair 2, ruling: repair 1 notes 3 and 4 accepted): a positive fit needs acceptance's
    # floor of 30 admitted paired cases, so the stand-in trials are 30 paired cases, not 6. The assertions stay.
    fast, slow = selector.mode_variants()
    found = []
    for case in range(30):
        for variant, resolved, cost in ((fast, case % 2 == 0, 6.0), (slow, True, 30.0)):
            found.append(EvaluatedTrial(digest(["trial", case, variant.id]), f"case-{case}", "tuning",
                                        CONTEXT.domain, CONTEXT.uncertainty, CONTEXT.claim_kind, variant.id,
                                        resolved, cost, "tuning-harness", digest(["truth", case]), split="heldout",
                                        variant_digest=variant.definition_digest))
    return found


def test_a_policy_is_fitted_only_from_trials_the_evaluator_admits():
    """Without the evaluator's admission nothing is learned; with it the fit is a proposal with its digests."""
    assert selector.fit_mode_policy([], CONTEXT) is None
    assert selector.fit_mode_policy(trials(), CONTEXT) is None                      # no admission hook: cold
    assert selector.fit_mode_policy(trials(), CONTEXT, admit_trial=lambda t: False) is None
    one_mode = [t for t in trials() if t.variant_id == "fast"]
    assert selector.fit_mode_policy(one_mode, CONTEXT, admit_trial=lambda t: True) is None   # unpaired: no comparison

    policy = selector.fit_mode_policy(trials(), CONTEXT, admit_trial=lambda t: True, feature_sha256="f" * 64)
    # LEAD NOTE 2026-12-09 (w3b repair 2, ruling: repair 1 note 3 accepted): 30 paired cases are 60 trials.
    assert sorted(policy["order"]) == ["fast", "slow"] and policy["trials"] == 60
    assert policy["objective"] == "cost_subject_to_catch_and_acceptance" == rm.OBJECTIVE
    assert policy["policy_sha256"] == digest({k: v for k, v in policy.items() if k != "policy_sha256"})
    assert policy == selector.fit_mode_policy(list(reversed(trials())), CONTEXT, admit_trial=lambda t: True,
                                              feature_sha256="f" * 64)   # the same trials: the same frozen policy


def frozen(tmp_path, monkeypatch, policy, *, false_declines=0):
    """A policy file and the calibration artifact beside it, as a release would freeze them."""
    expected = signal_admission.Expected("mode_policy", "c" * 64, policy["candidate_sha256"], "claude",
                                         policy["policy_sha256"], policy["dataset_sha256"])
    n = 200
    row = {**vars(expected), "n_correct": n, "false_declines": false_declines,
           "observed_rate": false_declines / n, "wilson_upper": signal_admission._wilson_upper(false_declines, n)}
    (tmp_path / "mode_policy.json").write_text(json.dumps(policy), encoding="utf-8")
    (tmp_path / "calibration.json").write_text(json.dumps({"version": 1, "classes": [row]}), encoding="utf-8")
    monkeypatch.setattr(rm, "POLICY_PATH", tmp_path / "mode_policy.json")
    monkeypatch.setattr(rm, "CALIBRATION_PATH", tmp_path / "calibration.json")
    return expected


def test_a_policy_is_used_only_when_the_release_froze_its_admission(tmp_path, monkeypatch):
    """A well-formed policy file is not a trained policy: only a frozen, admitted identity makes it one."""
    monkeypatch.delenv("G6_LEARNED_ROUTER", raising=False)
    policy = selector.fit_mode_policy(trials(), CONTEXT, admit_trial=lambda t: True)
    expected = frozen(tmp_path, monkeypatch, policy)
    assert rm.POLICY_EXPECTED is None and rm.routing_policy() is None   # this release froze nothing

    monkeypatch.setattr(rm, "POLICY_EXPECTED", expected)
    used = rm.routing_policy()
    assert dict(used) == policy
    with pytest.raises(TypeError):
        used["order"] = ["slow", "fast"]

    monkeypatch.setenv("G6_LEARNED_ROUTER", "off")
    assert rm.routing_policy() is None
    monkeypatch.delenv("G6_LEARNED_ROUTER")

    other = {**policy, "order": list(reversed(policy["order"]))}            # edited after it was frozen
    (tmp_path / "mode_policy.json").write_text(json.dumps(other), encoding="utf-8")
    assert rm.routing_policy() is None
    frozen(tmp_path, monkeypatch, policy, false_declines=40)                 # its calibration misses the bound
    assert rm.routing_policy() is None
