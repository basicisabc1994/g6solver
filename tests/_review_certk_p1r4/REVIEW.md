# certk-p1 review 4 (range 8a43e84a..788e6ed4)

## 1. Verdict

Repair 3's claims hold for the bytes a pair submits, but two must-close findings remain. Both go to the follow-up
branch, because all three repairs are used.

What holds:
- The spec is mandatory, and it is refused before any Lean run.
- Regeneration plus byte equality refuses every review-3 forgery in submitted text (F1 to F4) before Lean starts.
- Axioms are admitted only by exact name.
- I found no model-region escape.

What remains:
- The checker still binds the JSON to the source through the regex `_Layout` parser, not through the spec's own
  `obligations` and `receipts` fields.
- Lines the spec itself supplies (`helpers` and `world`, which ruling 3 treats as non-authoritative) can hold a
  comment or nested-namespace decoy. The parser reads the decoy; Lean reads the generated line.
- The result: a JSON receipt binding (leaf and proposition digest) and a claim digest that Lean never checked are
  accepted.
- This is review 3's root cause (F1 and F3). Regeneration closes it for submitted bytes, not for spec text.

One limit-class finding (L1) needs a ruling: the checker never checks what the tier theorem states.

Every finding below is Lean-backed. Real Lean 4.32.0 first compiles the generated source with no error, and the
source is the shared generator's own output for the spec passed in. So `accepted` is not Lean's rejection in
disguise, and it is not a regeneration mismatch.

## 2. Findings

All three fail at both 788e6ed4 and 8a43e84a. With a spec passed, 8a43e84a behaves the same way.

**F1 (must-close): a spec helper decoy rebinds a receipt's leaf and proposition in the JSON.**
- Nodes:
  - `tests/_review_certk_p1r4/test_review.py::test_receipt_binding_is_the_spec_receipt_not_a_helper_decoy[comment]`
  - `...[namespace]`
- Failure: test_review.py:116 `assert result['verdict'] == 'refused'`. The checker returns `accepted`, with reason ''.
- What the forged pair does:
  - The spec is SPEC, with `helpers` set to either `['/-', 'axiom r_cal1 : Receipt .bounded (True)', '-/']` or
    `['namespace Decoy', <same>, 'end Decoy']`.
  - Lean's `Change.r_cal1` stays the spec receipt `Receipt .tested (Obl.claim .calibration)`.
  - The JSON binds Change.r_cal1 to strength `bounded-checked` and to claim_sha256 = sha("True").
- Why it matters:
  - A receipt minted for a trivial proposition would discharge the calibration obligation.
  - The format requires the "exact proposition digest" and leaf for each receipt axiom.
  - The honest binding (`tested`, sha("Obl.claim .calibration")) is refused instead, with BINDING.
- Causes:
  - checker.py:334-335: `layout.receipts` is a dict built by `^axiom (r_...) : Receipt ...$` over the whole body,
    so the last textual match wins, comments and other namespaces included.
  - checker.py:400-405 compares the JSON against that dict.
  - checker.py:562 returns only names from `spec['receipts']`; the spec's `leaf` and `proposition` are never
    compared to the JSON.
  - checker.py:336-337 (`layout.declared`) also files `Change.Decoy.r_cal1` as `Change.r_cal1`, so the
    unused-declaration check is evaded too.
- Exact-name admission passes, because the name `Change.r_cal1` is in the spec's receipts.

**F2 (must-close): a spec world decoy rebinds a claim digest.**
- Node: `tests/_review_certk_p1r4/test_review.py::test_claim_digest_is_the_spec_claim_not_a_world_decoy`
- Failure: test_review.py:134. The checker returns `('accepted', '')`; the test expects
  `('refused', G6_E_CERTIFICATE_DIGEST)`.
- What the forged pair does:
  - `world` gains a `/- ... -/` copy of `def Obl.claim` whose calibration arm is `True`.
  - The JSON's calibration claim_sha256 = sha("True").
  - Lean checks `Observed "escape bound ... tier 1 bar"`.
- Cause:
  - checker.py:330 → `_arms`, checker.py:346: `body.split(head, 1)` takes the first textual occurrence, even inside
    a comment.
  - It is compared at checker.py:395, never against `spec['obligations'][i]['claim']`.
  - This is review 3's F1, reachable again through spec text.

**L1 (limit, needs a ruling): the tier theorem's statement is never checked.**
- Nodes: `tests/_review_certk_p1r4/test_review.py::test_tier_theorem_must_state_the_tier_bar[1]` and `[3]`
- Failure: test_review.py:149. The checker returns `accepted`.
- What the forged pair does: the spec policy is `['theorem tier{t}_ok : True := trivial']`, with tier t. The JSON
  claims tier 1, or tier 3, with an open row.
- Causes:
  - checker.py:379-381 and 381: the trailer only names `tier{t}_ok`, and `#print axioms` sees only standard axioms.
  - generator.py:121 writes free policy lines.
  - Nothing checks that the theorem proves `∀ o, ok t o = true` (format lines 105-106), or ties the policy to the
    contract.
- Why it is a limit: it needs a spec that is itself wrong, and the spec is G6's authority by design. But it shows
  that the checker trusts the spec's policy and tier entirely. Tier 3 is accepted with no leanchecker run and no
  separate principal.
- Possible fix: a generated `example : ∀ o, ok t o = true := tier{t}_ok` probe line, plus a fixed policy template.

Possible fix for F1 and F2 (the lead's choice):
- bind `claim_sha256` to `spec['obligations']` and the receipt leaf and proposition to `spec['receipts']` (both
  before Lean);
- or refuse comment, `namespace` and `end` lines in the spec's `world`, `helpers` and `policy`.

## 3. Answers

**(a) Regeneration.**
- No model-region escape was found.
- Regions are extracted between the markers and reinserted verbatim, so byte equality forces region = submitted
  text. The region grammar refuses comments, strings, `«»`, `#`, `` ` ``, command words and unbalanced brackets, and
  `screen` refuses run_tac, run_elab, ofReduceBool, axiom and so on.
- Controls (all refused, all pass):
  - `by exact (by_elab ...)`. The grammar admits `by_elab`, a core term, but an Init-only file has no `Lean.*`,
    so Lean errors.
  - NBSP after `by`. Python strips it; Lean errors.
  - A dedented tactic, which ends the by block; Lean errors.
- Line endings and BOM: a CR anywhere and a leading BOM are refused. U+FEFF inside a region is Cf, so `screen`
  refuses it.
- Nonce: it is read from the submitted trailer, its format is checked, and it is regenerated. Freshness is not
  checked, and cannot be without a record. This is harmless while regions cannot print.
- Every layout, shape, status and spec check runs before `lean --version`:
  - `test_control_missing_branch...` shows the parser still refuses first.
  - `test_control_spec_is_mandatory...` passes at 788e6ed4 and fails at 8a43e84a, as intended.
- Only dependency-derived checks run after Lean.
- But the defence-in-depth parser is not closed against spec text: F1 and F2.

**(b) The spec as an input.**
- Who supplies it: only the caller of `check_certificate`. No production caller exists in src.
- Nothing binds the spec to the pair. The JSON's `contract`, `catalogue` and `checker.generator_sha256` are never
  compared with it. So "mandatory spec" means "the source is what this spec generates", and the spec is the whole
  trust root.
- Of the spec's fields, the checker uses `receipts` only for names (F1). It uses `obligations` only via regenerated
  text (F2). `policy` and `tier` are trusted verbatim (L1).
- The generator ignores only `models[].proof`, which is replaced by the regions.
- An inconsistent spec, `open` or `evidence` against the JSON, is caught: status arms give DISAGREEMENT, and the
  trailer for the tier gives LAYOUT.
- A spec that sanctions a forged strength still meets Lean's type mismatch
  (`test_control_forged_strength_under_its_own_spec...`, passes).

**(c) Exact-name admission.**
- Holds for distinct constants.
- With real Lean, these are refused:
  - a spec world `axiom _native_forge : False` reached through a helper theorem, with NONSTANDARD_AXIOM;
  - a `Change.Decoy.r_cal1 : Obl.claim .calibration` used as proof, with BINDING.
- Repair3's synthetic cases cover `«propext»`, `Lean.ofReduceBool.extra` and `Lean.trustCompiler_forge`.
- Collisions:
  - Lean forbids a private and a public declaration with the same name.
  - Generated aliases cannot carry universes or `_root_`.
  - So no different axiom prints as a spec receipt's name.
- The gap is the binding behind the name: a receipt's proposition and leaf come from the regex, not the spec (F1).
  A helper decoy changes them.
- The native rule is known and not re-reported.

**(d) The lead note.**
- No test passes for a wrong reason in a way that hides a defect.
- Weakened, not wrong:
  - The old spec-less layout tests (p1r1 `test_layout_refused_before_any_lean_run[missing_branch]`, repair1 F6) now
    cannot tell the parser's refusal from the byte comparison's, because both are LAYOUT.
  - My control shows that the parser still refuses first, by its detail.
- p1r3's F1 to F4 nodes now pass through LAYOUT by regeneration. Their parser defect still exists and is reachable
  through spec text: F1 and F2 here.
- The golden forged_strength is now LAYOUT: no spec can regenerate it, since its header says proved and its branch
  says tested. Lean's type-mismatch oracle stays in test_golden. Under its own spec, the checker reaches
  ELABORATION_FAILED.
- The p1r1/p1r2 edits only add `spec=base.SPEC`, and their assertions are unchanged.

**(e) Regressions at 788e6ed4.**
- No new regressions.

| Suite | Result |
|---|---|
| golden | 46 passed |
| checker | 31 passed, 4 failed (the known native list) |
| repair1 | 45 passed |
| repair2 | 20 passed |
| repair3 | 32 passed |
| generator | 11 passed |
| p1r1 | 29+1 passed, 1 failed (see below) |
| p1r2 | 46 passed |
| p1r3 | 32 passed |

- The p1r1 failure is `test_native_character_digest_uses_the_canonical_type`. It fails with NONSTANDARD_AXIOM on
  `...native_decide.ax_1_1`, the same known native root cause. It is not in the brief's list, but it belongs to the
  same follow-up.

## 4. Unreproduced suspicions

- A spec `world` or `helpers` line could hold `set_option debug.skipKernelTC true`, `#eval`, `notation` or `macro`.
  The spec's own lines are never screened. Only an adversarial spec reaches this.
- The native digest for `Lean.ofReduceBool` is the digest of its generic type, not of the proposition evaluated. It
  is part of the unfinished native rule, so not tested.
- A claim ending in `-- comment` is hashed with the comment. This is spec text (review 3 noted it).

## 5. Stopped or not run

- Nothing was stopped: no WinError 5, no 300 s timeout.
- Not run: tests/lean/test_check_proof.py (17), test_search.py (2) and the end-to-end example. These are stated
  limits that need an isolation backend.
- `uvx ruff` was not run, because it may need a download.
- The snapshots (53 MB each, over the 50 MB cap) and the runs/ folders were deleted.

## Rerun

From the worktree root, in PowerShell with the sandbox off. Set fresh CLAUDE_CONFIG_DIR, CODEX_HOME, G6_HOME, TMP and
TEMP for the outer process, and set G6_LEAN to the real Lean 4.32.0 lean.exe. Then run:

    <venv python> -X utf8 -B tests/_review_certk_p1r4/run_review.py --rev 788e6ed4 --suite review

- `--suite` takes one of review, golden, checker, repair1, repair2, repair3, generator, p1r1, p1r2, p1r3.
- Each file runs in its own process, with fresh per-run folders, G6_CLAUDE and G6_CODEX naming a missing program,
  and G6_DISABLE_LLM=1.
- Results go to results/<suite>-<rev8>.json.
