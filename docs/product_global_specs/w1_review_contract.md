# W1 review contract

This tranche implements the default preservation binding (W1 step 1). The
investigator, shared budget, custody/authentication integration, W1 events and
repair retention are pending the required preservation review.

When no normative requirement was supplied, `review_patch` adds one requirement:
`g6-default-preserve`, kind `preserve`, provenance `stated`, origin
`default_preserve`:

> The unchanged baseline checks selected for the changed Python modules still pass.

The requirement binds only individual pytest nodes G6 observed in lane B's
per-file runs. Their source must exist as a regular file at the resolved base,
match the current file byte for byte before the run, and have G6's pre-run
machinery capture. The file's run must load the changed code from the reviewed
tree. Each passing patch check needs a passing, phase-readable base control.
Empty, skipped, uncollected, inconsistent and incomplete runs cannot create
support. The existing closing snapshots still invalidate evidence after an edit.
Caller-supplied change requirements retain their existing independence rule.

Stop's final review requests this same binding through `review_patch`. It adds
no second investigator. `G6_DEFAULT_REQUIREMENT=off` disables the binding;
`G6_W1_REVIEW=off` retains the preceding review path. Both settings also retain
Stop's preceding task-text request. Existing public API and MCP schemas are
unchanged.

The off-switch contract is the complete reply the product gave before W1. The
legacy fixture keeps its historical name, `w1_legacy_df12aed7.json`, but the
0.4.0 rc must use its own pre-W1 base, `d5dbee80077148dc4b69cf02e253f1607dcd45d1`.
That base's touched-test selection note now says only `test_*.py` is selected,
not `*_test.py` (commit `43192948`); this changes `assessment.unknowns` and the
rendered report. The rc base and merged W1-off reply otherwise match exactly.

Regenerate from the worktree using the test venv's Python:

```powershell
python -X utf8 tests/harness/regenerate_w1_legacy.py d5dbee80077148dc4b69cf02e253f1607dcd45d1
```

The generator reads that commit's complete `src` tree with `git archive`, loads
its actual review implementation and dependencies from a fresh `.build`
directory, and applies the test's recorded offline inputs. Only
`assessment.scope.seconds` is omitted, as in the assertion. It never derives
the expected reply from the implementation under test. Capturing a reply does
not replace running the acceptance tests.

Preservation support is not task correctness. An incomplete implementation can
preserve old tests. Selection does not prove exercise; code-loading observations
are required and still do not prove behavioral coverage. These are scoped review
readings, not a verified certificate or permission to merge.

The remaining W1 mechanisms must retain these limits:

- A quote shows no entailment.
- No proof of the whole rejection layer (H1) is established. Formal results are
  bounded and count only when replayed on the same code.
- Character limits are not token limits.
- Deep tool-using investigation stays opt-in.
- Unadmitted classes are notes.
- Exact aggregate token prevention is not established by the existing CLI and
  character wrappers.
- A missing event or receipt is missing evidence, never a successful run.

This patch does not claim the remaining mechanisms or installed host behavior
are implemented or operationally validated. Real confined synthetic preservation
and negative-control runs must be repeated by the lead outside this sandbox.
