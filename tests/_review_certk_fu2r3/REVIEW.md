# certk-p1-fu2 review 3 (4a49ffa7..a647334d)

Run: `python -X utf8 -B tests/_review_certk_fu2r3/run_review.py --rev REV --suite review` (fu2r2's interface; new suites `fu2_repair3`, `fu2_repair3c`, `fu2r2`, `lean_check_proof`, `lean_search`). `batch.ps1 -Rev REV -SuiteList 'a;b|k-expr'` runs a list. G6_LEAN is read from the environment, or else from the pinned toolchain under the user's elan home.

Review nodes: 21. On a647334d, 6 fail, 13 pass and 2 skip. On 4a49ffa7 the result is the same: the same 6 fail.

## 1. Verdict

**Must-close: yes. There is one must-close finding (F1, claim 5) and one limit finding (F2, claim 2).** Both already fail on 4a49ffa7.

E1, E2 and E4 are closed: fu2r2 has 22 passed, plus E3 as its strict xfail. N1 and D1 to D3 stay closed. No false claim certified in any probe.

## 2. Findings

**F1 (must-close, claim 5 "every stage path-free"; product path). The isolation refusal keeps part of the Lean folder path.**
- Nodes: `test_isolation_refusal_detail_is_path_free_for_a_lean_folder_with_a_space[Jane Doe-Doe | OneDrive - Contoso-Contoso | O'Brien-Brien]`.
- Failure line: test_review.py:145. The detail reads ``runner: `boundary`: [G6_E_ISOLATION_UNAVAILABLE] ... the Windows AppContainer cannot read <path> Doe\\.elan\\toolchains\\leanprover--lean4---v4.32.0\\bin, <path> Doe\\.elan\\...``. For the apostrophe case it reads `<path>'Brien\\.elan\\toolchains\\...`.
- Setup: product `check_certificate`, with no execute override and no unconfined permission. Lean sits at `<home with a space or an apostrophe>\.elan\toolchains\...\bin`. The stand-in answers `--version` exactly as 4.32.0 does. No other Lean process starts.
- Causes:
  - confine.py:858 joins the folders it cannot read without quotes.
  - runner.py:159 raises that text.
  - checker.py:583 hands it to `format_detail`.
  - trusted.py:54's token rule splits unquoted tokens at whitespace, and an apostrophe opens a quoted token. So only `C:\...\Jane` or `C:\...\O` is masked.
- This is E4's leak class at the isolation stage. A user named "Jane Doe" with a default elan install hits it on every product check where no AppContainer grant exists.
- Control: a folder without a space or an apostrophe is fully masked (passes).
- 4a49ffa7: fails too.

**F2 (limit: pre-existing and fail-closed; must-close only if claim 2 covers it). An honest `unfold` of some Init definitions is refused.**
- Nodes: `test_honest_unfold_of_a_prelude_definition_certifies[Nat.sub 3 1 = 2 | Nat.mul 2 3 = 6 | Nat.add 2 3 = 5]`.
- Failure line: test_review.py:184, `'refused' == 'accepted'`. The detail is ``environment boundary: `eq_2`: environment declaration outside private namespace``. On 4a49ffa7 the name is `eq_def` or `eq_1`.
- The claims are true and the model is `by unfold Nat.sub; rfl`, which is in the closed grammar. Lean compiles it. `unfold` realizes `Nat.sub.eq_*` inside Proof. That is a Lean-generated lemma about a Prelude name, and the world introduced no name.
- These pass: `Nat.pred`, `Nat.min`, `Bool.not`, `Nat.log2` and `G6.Cert.Strength.rank`.
- Cause: Inspect.lean:113-116, which applies the namespace rule to every inventory name missing from the baseline. The doc's sentence "This includes every ... equation lemma" makes this by design.
- 4a49ffa7: fails too.

## 3. Answers

**(a) Alias ruling.** It holds.
- A world `instance`, `@[default_instance]`, `scoped instance`, `local instance` and `macro_rules` each make `2` mean 1 inside Proof, so the model's `rfl` proves "1 = 2". The control shows the Proof claim is provable and Lean refuses the honest `1 = 2`. All five are refused with LAYOUT, through dispatcher identity.
- The 3c Prelude-alias controls (decide, true, not, max) pass.
- The 3c escape nodes pass: export, open/alias, root, notation and macro.
- Guillemet and unicode names cannot enter the product grammar (`_NAME` is ASCII; `«` is refused in proofs).

**(b) Inventory and replay.** fu2r2 E2 (skipKernelTC) now refuses. My two kernel-skipped probes were refused by Lean itself, so they are skipped:
- a non-positive inductive (the kernel's positivity check runs even with skipKernelTC);
- a self-referential theorem (termination).

The replay starts from the honest base. A forged copy of a Prelude-named constant is never used for checking, and `sameConstant` ties it to base. Attribute entries such as simp, instance and reducible on Prelude names add no constant and cannot make a false proposition kernel-provable. Only the six forbidden compiler entries are refused, which matches the doc. F2 is the false-refusal side of this.

**(c) Dispatcher binding.** It holds. The value must be Expr-equal to Clean's, and every referenced non-axiom constant must be `sameConstant`, transitively. implemented_by, extern and csimp entries are refused (fu2_repair2, 55 passed). Reducibility and instances cannot reach `whnf`, which runs only in Clean.

**(d) Paths and the cap.**
- The missing-Lean message names G6_LEAN plus the install steps and never echoes the value (3c, fu2r2 E4, lean m1 and no_lean pass).
- A compiler-stage import error that lists the toolchain search path is masked when the path has no space (passes).
- Every detail is at most 400 characters.
- F1 is open.

**(e) collectAxioms.** Without permission, sorryAx, ofReduceBool and user axioms are refused (checker, fu_repair3). E3 stays a ruled limit. On the product path, axiom declarations and dotted declaration names are outside the grammar, so the owner-prefix check cannot be reached with a forged auxiliary.

**(f) Regressions at a647334d: none.** Lead notes d22fda80 and a647334d change no `src` code. 73890a64's test edits follow the 2026-12-10 ruling.

| Suites | Result |
| --- | --- |
| golden | 46 passed |
| checker | 34 passed, plus the ruled xfail |
| generator | 11 passed |
| repair1, repair2, repair3 | 45, 20, 32 passed |
| fu_repair1, fu_repair2 | 116, 80 passed |
| fu_repair3 (3 chunks) | 42 + 15 + 301 passed |
| fu_repair3c | 34 passed |
| fu2_repair1, fu2_repair2 | 29, 55 passed |
| fu2_repair3, fu2_repair3c | 19, 15 passed |
| p0, p0r2, p0r3, p0r4 | 65, 152, 24, 13 passed |
| p1r1, p1r2, p1r3, p1r4 | 31, 46, 32, 13 passed |
| fu2, fu2r1 | 31, 24 passed |
| fu2r2 | 22 passed, plus the E3 xfail |
| fu1 | 39 passed, 1 failed (the known L1-residual) |
| lean_check_proof | 38 passed, 17 failed (all G6_E_ISOLATION_UNAVAILABLE) |
| lean_search | 34 passed, 2 failed (isolation, one of them through SEARCH_EXHAUSTED) |

## 4. Unreproduced suspicions

1. The same per-token rule would leak at the compiler stage: Lean's unknown-import message lists the toolchain path. I could not put a real toolchain under a folder with a space, because Lean resolves a junction to its real path.
2. Other confine texts name folders without quotes: the guarded-folder text (confine.py:850) and `import_failure` (:268). They have the same F1 cause.
3. fu2r2 suspicions 1 to 4 still apply. I found no stage that emits `file:///` URIs.

## 5. Stopped tests

- None stopped. fu_repair3 ran in three `-k` chunks.
- Two probes were skipped because Lean itself refuses them (see (b)).
- The `tests/lean` failures need an isolation backend (known).
- `test_end_to_end_example.py` was not run (known: no host model).
