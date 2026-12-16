# certk-p1-fu2 review 2 (1b5058f5..9d889b89)

Run: `python -X utf8 -B tests/_review_certk_fu2r2/run_review.py --rev REV --suite review`. G6_LEAN names Lean 4.32.0 `lean.exe`; if it is unset, the runner reads the pinned toolchain from the user's elan home. `batch.ps1 -Rev REV -SuiteList 'a;b|k-expr'` runs a list of suites. The suites are the same as fu2r1's, plus `fu2_repair2` and `fu2r1`.

The review has 23 nodes. On 9d889b89, 5 fail and 18 pass. On 1b5058f5, 8 fail, 8 pass and 7 skip.

## 1. Verdict

**Must-close: yes. There are two findings: E1 (clean boundary) and E4 (detail ruling).** E2 and E3 are pre-existing limits of the inspector entry, which is test-only.

N1 is closed. At head, `min`, `xor` and `compare` redeclarations are refused, and at 1b5058f5 they certify. D1 to D3 are closed: fu2r1's 24 nodes pass. I found no false claim that certifies on the product path.

## 2. Findings

**E1 (must-close, claim 3, test-only entry; same standing as D3): the clean boundary accepts a false claim.**
- Node: `test_clean_boundary_reads_a_submitted_body_through_clean_definitions`. Failure line, test_review.py:184: `assert '' == 'G6_E_CERTIFICATE_LAYOUT'`, so the result is accepted.
- The obligation claims `1 = 2`, and the model proves only `True`.
- How the Proof module is set up:
  - It drops `deriving Repr`.
  - It defines its own constant under the name of the shared matcher Lean gives the dispatcher (`<ns>.instReprObl.repr.match_1`). That constant ignores its branch and returns `True`.
  - The dispatcher calls it with the honest branch `fun _ => 1 = 2`.
- Lean compiles this with the kernel on. The control proves `Obl.claim .goal` by `trivial`, and the honest source does not compile.
- Cause: Inspect.lean:127-133. `whnf` of the submitted dispatcher body runs in the clean environment (`withEnv clean`). A name that exists in both environments is unfolded with the clean definition, not with the one that gives the Proof evidence its meaning. Nothing checks that the dispatcher's value or the constants it calls match Clean's.
- 1b5058f5: the test skips, because the boundary does not exist there.
- Product path: closed by the byte-for-byte regeneration.

**E2 (limit: pre-existing, test-only entry; must-close if the inspector must not depend on the grammar, as for D3): `set_option debug.skipKernelTC true` adds an unchecked proof.**
- Node: `test_kernel_skipped_model_is_refused`, :209. The result is accepted.
- Setup: `unsafe def g6loop : False := g6loop`, then `goal_proof : 1 = 2 := False.elim g6loop` with the kernel skipped.
- `collectAxioms` reports no axioms. The control (kernel on) gives Lean's kernel error.
- Cause: Inspect.lean:249-257. The inspector imports Proof.olean, and no declaration is replayed through the kernel. The environment diff does not look at options.
- 1b5058f5: fails too.

**E3 (limit: pre-existing, test-only entry): the native allow-list checks only the name.**
- Node: `test_user_axiom_named_as_a_native_auxiliary_is_refused`, :237. With native permission, the result is accepted.
- `axiom flag_fact._native.native_decide.ax_1_1 : 1 = 2` is accepted and reported in `native_types`.
- Control: real `native_decide` refuses `1 = 2`, and an honest helper produces an axiom with the same name shape.
- Cause: Inspect.lean:145-149 and :224-225. Nothing checks that it is an actual `native_decide` auxiliary, or that `Lean.trustCompiler` or `ofReduceBool` comes with it.
- 1b5058f5: fails too.

**E4 (must-close, claim 6 "path-free"): a runner-stage detail keeps part of an absolute path.**
- Nodes: `test_runner_detail_is_path_free_for_a_lean_path_with_a_space[Jane Doe|OneDrive - Contoso]`, :274.
- With a G6_LEAN path that contains a space, the detail is ``runner: `boundary`: ... names <path> Doe\\bin\\lean.exe, which is not a program here``. This is product `check_certificate` with no explicit Lean, and no Lean starts.
- Cause:
  - runner.py:58 puts the setting's value in the reason without quotes.
  - trusted.py:45 splits tokens at whitespace.
  - checker.py:582 passes the result on.
  - The ruling's per-token rule then masks only `C:\...\Jane`, and the user-name segment stays in the detail.
- Control: a path without a space is fully masked (passes).
- 1b5058f5: fails too, with the whole path in the detail.

## 3. Answers

**(a) Environment diff.**
- Every test of the six attribute entries passes (fu2_repair2, 55 nodes), on world, private and Prelude targets.
- `macro_inline`, `inline` and `specialize` are optimisation hints and do not change results. `computed_field` works through `implemented_by`. I found no other attribute that changes what `native_decide` computes.
- The diff does not inventory options (E2), realized equation lemmas outside the namespace (an honest `unfold` passes, as in fu2r1), instances, or `simp` and `reducible` entries. The clean boundary covers how these affect claims.

**(b) Clean boundary.**
- Expected statements are elaborated in a process with no world bodies.
- The weak point is the comparison. It reduces the submitted dispatcher with Clean's definitions (E1). Fix: compare the dispatcher value and its matcher in the Proof environment, or require them to be identical to Clean's.

**(c) Inspector trust and formatter.**
- Reply framing holds: fu_repair3c (34) and fu2 pass.
- The cap holds for non-BMP characters, `é`, `\`, `"` and control characters at 900-character identifiers. Stage and identifier come first.
- Path masking: E4.

**(d) collectAxioms.**
- `sorryAx` and `ofReduceBool` without permission are still refused.
- The name-only allow-list can be fooled on the test-only entry (E3). The strict xfail still holds.

**(e) Lead note 5ac15672.**
- The 59 nodes keep REFUSED and LAYOUT, and all pass.
- `test_checker_fu_repair3.py:22-23` still says `output[:800]`, with `DETAIL_CAP = 800`. This is weaker than the 400 ruling and stale, but not a verdict change.
- The 400 cap is enforced (trusted.py:22). fu2_repair2 `test_stage_details` asserts 400, and so does my alias probe on product-path refusals (passes).

**(f) Regressions at 9d889b89: none.**

| Suites | Result |
| --- | --- |
| golden | 46 passed |
| checker | 34 passed, plus the ruled xfail |
| generator | 11 passed |
| repair1, repair2, repair3 | 45, 20, 32 passed |
| fu_repair1, fu_repair2 | 116, 80 passed |
| fu_repair3 (2 chunks) | 42 + 316 passed |
| fu_repair3c | 34 passed |
| fu2_repair1, fu2_repair2 | 29, 55 passed |
| p0, p0r2, p0r3, p0r4 | 65, 152, 24, 13 passed |
| p1r1, p1r2, p1r3, p1r4 | 31, 46, 32, 13 passed |
| fu2, fu2r1 | 31, 24 passed |
| fu1 | 39 passed, 1 failed (the known L1-residual) |

## 4. Unreproduced suspicions

1. `file:///C:/...` URIs and tokens such as `path:C:\...` are not classed as absolute (trusted.py:31-34). I found no stage that emits them.
2. `compiler_detail` walks back to the previous dotless `def`/`theorem` header. An error in a `def Obl.claim` arm therefore names the preceding world or Prelude definition. This is misleading, but not a leak.
3. Inspect.lean:268-269 picks the SORRY or AXIOM code by substring over the raw exception text. A Lean error that quotes user text can change the code, but it still refuses.
4. fu2's `findSysroot` PATH suspicion still applies.

## 5. Stopped tests

- None. fu_repair3 ran in two `-k` chunks to stay under 300 s each.
- Not run: `tests/lean/test_check_proof.py`, `test_search.py` and `test_end_to_end_example.py` (known environment limits).
