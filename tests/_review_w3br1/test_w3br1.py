# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Review 1 of W3b: adversarial probes. Each test states what should hold; a failure is the finding."""
from __future__ import annotations

from g6.cognitive_bridge.metacognition import EvaluatedTrial, ProblemSignature
from g6.core import selector
from g6.core.ledger import digest
from tests.harness.test_learning_intake import CLAMP, check, rig  # noqa: F401

CONTEXT = ProblemSignature("software_engineering", "bug_fix", "patch", 1, 100)


def test_a_patch_that_removes_the_symbol_a_regression_check_guards_still_reruns_that_check(rig):
    """A retained reproduction guards clamp(). A later patch deletes clamp (callers now break). The regression check
    would fail on that patch; marking it stale and not running it lets the breaking patch pass the check unseen."""
    rig.outcomes[(CLAMP, False)] = "failed"
    rig.review([check("c-clamp", "test_clamp_kept.py", CLAMP, test="test_clamp")], files=("other.py",))
    # the breaking patch: clamp is renamed away; the module itself remains
    (rig.repo / "other.py").write_text("def clamp_v2(value, top=10):\n    return min(value * top, 100)\n",
                                       encoding="utf-8", newline="\n")
    runs = len(rig.runs)
    done = rig.review(files=("other.py",))
    assert len(rig.runs) > runs, ("retained regression check was not rerun", done.retained.skipped)


def test_a_mode_policy_is_not_fitted_from_unpaired_single_trials():
    """fit_mode_policy promises a fit from PAIRED trials of both modes. One fast trial on one case and one slow
    trial on a different case are not a paired comparison, and one trial per mode is no sample."""
    fast, slow = selector.mode_variants()
    trials = [EvaluatedTrial(digest(["t", case, v.id]), f"case-{case}", "tuning", CONTEXT.domain,
                             CONTEXT.uncertainty, CONTEXT.claim_kind, v.id, resolved, cost, "tuning-harness",
                             digest(["truth", case]), split="heldout", variant_digest=v.definition_digest)
              for case, v, resolved, cost in ((0, fast, True, 6.0), (1, slow, False, 30.0))]
    policy = selector.fit_mode_policy(trials, CONTEXT, admit_trial=lambda t: True)
    assert policy is None, policy
