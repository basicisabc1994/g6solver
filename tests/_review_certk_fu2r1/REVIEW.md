# certk-p1-fu2 review 1 (1b5058f5..5ac15672)

Run: `python -X utf8 -B tests/_review_certk_fu2r1/run_review.py --rev REV --suite review`, with G6_LEAN set to the Lean 4.32.0 `lean.exe`. Other suites: `fu2_repair1`, `fu2`, plus every suite from fu2's runner. `batch.ps1` runs a list of suites.

The review has 24 nodes. On 5ac15672, 7 fail and 17 pass. On 1b5058f5, 8 fail, 10 pass and 6 skip (those tests need the new boundaries).

## 1. Verdict

**Must-close: yes, two findings (D1, D2), both against the lead's detail ruling in 5ac15672. Neither affects soundness:** every affected case is refused with the right code. I found no false claim that certifies on the product path. N1 is closed.

## 2. Findings

**D1 (must-close, detail ruling): a collision refusal names neither the identifier nor the boundary.**
- Nodes: `test_collision_detail_names_the_identifier_when_other_owned_names_sort_first[max|not|decide]`.
- Setup: three ordinary world defs (`aa1` to `aa3`) plus the colliding one.
- Failure, test_review.py:147: the detail is four `"severity":"information"` messages, ``Unknown identifier `aa1` `` and so on. It is cut at 800 characters, before the guard's `unexpected success` error.
- Cause:
  - trusted.py:141 emits two `#check_failure` guards per owned name, in sorted order. Each guard that passes prints an information message.
  - trusted.py:215 keeps `output[:800]`, the head of the output, not the error message.
- Control: with only the colliding name, the detail meets the ruling (that node passes). This is the lead note's own fixture shape.
- 1b5058f5 also fails these nodes, because N1 accepts the spec there.

**D2 (must-close, detail ruling: at most 800 characters): inspector-stage details have no cap.**
- Nodes and lengths:
  - `test_inspector_stage_refusal_detail_is_capped[clean_claim_mismatch]`: 933 characters.
  - `test_inspector_stage_refusal_detail_is_capped[sorry_axiom]`: 999 characters, code SORRY.
  - `test_environment_boundary_detail_is_capped_on_the_test_only_entry`: 951 characters.
- All three use one legal 900-character identifier. The failure lines are test_review.py:188 and :203.
- Cause:
  - Inspect.lean:224 uses `e.toString` with no cap. The messages include names, at :63, :102 and :194.
  - trusted.py returns `reply["detail"]` unbounded, and checker.py:566 passes it on.
- On 1b5058f5:
  - `sorry_axiom` also fails, so that part is older than this range.
  - `clean_claim_mismatch` passes, with a different, short refusal.
  - The environment-boundary node skips.

**D3 (limit, test-only entry): `@[implemented_by]` changes what `native_decide` proves, and neither boundary sees it.**
- Node: `test_implemented_by_changes_a_native_decided_world_fact`.
- Setup: the world says `flag 0 = false`, and native permission is on. Inserting `@[implemented_by flagImpl]` lets a helper prove `flag 0 = Bool.true`.
- Failure, :272: `inspect_environment` returns reason `''`, accepted. The control confirms the claim is false under `flag`'s own definition.
- Cause: the environment diff (Inspect.lean:55-78) inventories constants, aliases and parser entries only. Compiler attributes are not checked.
- Why it is a limit:
  - The grammar refuses `@[`, `implemented_by` and `extern`.
  - The attribute adds no name, so claim 2's wording does not cover it.
  - Native rows are capped at bounded-checked.
- It is still a real gap in the independent boundary.

## 3. Answers

**(a) Environment diff.**
- These are refused, and the fu2_repair1 suite passes (29):
  - export, `open ... in export`, `_root_` and namespace-escape defs, non-local notation and macro.
  - Every alias tested: decide, true, not, max, some, default, toString, pure, and fu2's 31 nodes.
- `toString` and `pure` are accepted on 1b5058f5, which confirms the N1 class.
- These are not inventoried, but the clean boundary refuses them (4 controls pass):
  - instances, `attribute [instance]`, `local notation`, `local macro_rules`.
- An honest `unfold` of an Init or Prelude definition is accepted. Its realized equation lemmas lie outside the namespace, and there is no false refusal (3 controls).
- Not inventoried: compiler attributes (D3).

**(b) Clean elaboration.**
- The Clean source has no world bodies, helper proofs or models (repo test).
- Equality is `Expr ==` after `whnf` in Clean. An equal Expr with unchanged Prelude constants (`sameConstant`) means the same thing in Proof. I found no accepting disagreement.
- Fail-closed side effect: a claim with a nested proof (`keep 1 (by rfl) = 1`) is refused as "clean structural claim mismatch" even when honest.
  - The generated dispatcher def moves the proof into an auxiliary declaration; the axiom type keeps it inline.
  - 1b5058f5 also refused it, differently.

**(c) Inspector trust boundary.**
- Fu2's reply-mutation nodes pass, and fu_repair3c's matrix (34) passes.
- Submitted text reaches the reply only as escaped names inside `detail`.
- The detail is unbounded (D2).

**(d) collectAxioms and the native allow-list.**
- sorryAx and `ofReduceBool` without permission are refused (fu2 controls).
- I could not fool the owner-prefix check. Only native auxiliaries can carry the prefix, and the private helper stays refused (the strict xfail holds).
- See D3 for compiler attributes.

**(e) Lead note 5ac15672.**
- The diff changes only detail assertions. REFUSED and LAYOUT are kept in all 59 nodes, and all pass.
- The restated check matches the ruling's wording.
- Its fixture is the only shape where the code meets the ruling:
  - With other owned names present, the code breaks the ruling (D1).
  - The 800-character cap is vacuous at the compiler stage and unenforced at the inspector stage (D2).
- I found no path leak.

**(f) Regressions at 5ac15672: none.**

| Suites | Result |
| --- | --- |
| golden | 46 passed |
| checker | 34 passed, 1 xfail |
| generator | 11 passed |
| repair1, repair2, repair3 | 45, 20, 32 passed |
| fu_repair1, fu_repair2 | 116, 80 passed |
| fu_repair3 | 358 unique nodes, all passed (3 chunks) |
| fu_repair3c | 34 passed |
| fu2_repair1 | 29 passed |
| p0, p0r2, p0r3, p0r4 | 65, 152, 24, 13 passed |
| p1r1, p1r2, p1r3, p1r4 | 31, 46, 32, 13 passed |
| fu2 | 31 passed (N1 closed) |
| fu1 | 39 passed, 1 failed (the known L1-residual) |

## 4. Unreproduced suspicions

1. Private world names carry the module name, so the Proof and Clean names could differ. If they do, a claim about a `private def` would be falsely refused. Fail-closed, and not tested.
2. The environment diff does not inventory namespace registrations, docstrings, `@[simp]` or reducibility attributes. These change no claim meaning that the clean boundary would miss. Only (D3)-type compiler attributes matter.
3. Fu2's suspicion 1 (`findSysroot` uses PATH on Linux/macOS) still applies.

## 5. Stopped tests

- None stopped, and nothing failed with WinError 5 or a temp ACL.
- fu_repair3 ran in three `-k` chunks to stay under 300 s each.
- Not run, as known environment limits: `tests/lean/test_check_proof.py`, `test_search.py`, `test_end_to_end_example.py`.
