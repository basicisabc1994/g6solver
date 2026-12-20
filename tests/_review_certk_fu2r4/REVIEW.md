# certk-p1-fu2 review 4 (2e8ff5e1..8f9d5691)

Run: `python -X utf8 -B tests/_review_certk_fu2r4/run_review.py --rev REV --suite review` (fu2r3's interface; new suites `fu2_repair3c2`, `fu2_repair3c3`, `outside_confined`, `fu2r3`). G6_LEAN/CERTK_REVIEW_LEAN are read from the environment. Lean is never started by these tests: each one swaps `confine.plan` for a no-backend Plan (or a Plan subclass) under `G6_REQUIRE_ISOLATION=1`.

Review nodes: 37. On 8f9d5691, 15 fail and 22 pass. On 2e8ff5e1, 22 fail and 15 pass (the base reads Plan.why, so every absent-reason and bound-Plan node fails there, as expected).

## 1. Verdict

**Must-close: yes. Two findings are must-close against the claims as written (F1 claim 3, F2 claim 2).** Both are new, but neither can be reached on the product path until the held `Plan.non_path_reason` hunk is issued. The lead may rule them issuance conditions instead. There are also two limits (F3, F4). The absent-reason branch and review 3's F1 are closed.

## 2. Findings

**F1 (MUST-CLOSE, claim 3, new). A present `non_path_reason` carries paths unmasked at all three entry points.**
- Nodes: `test_present_reason_cannot_smuggle_a_path[drive-and-posix-path | quoted-path-with-space | lean-position-prefix - checker | run | run_certificate]` (9 nodes).
- Failure: test_review.py:111 `path_free`, e.g. `('Jane', '... Lean was not run. AppContainer could not read <drive>:\\Users\\Jane Doe\\.elan\\... or /home/<name>/...')`.
- Cause: runner.py:59-62 puts the reason in verbatim. trusted.py:95 then calls `format_detail(..., mask_paths=False)`, which also turns off the `file:line:column` strip (trusted.py:79). The doc (completion_certificate_format.md:255, "preserved without path masking") states this on purpose, so it contradicts claim 3.
- 2e8ff5e1: passes, because the base never reads the field.

**F2 (MUST-CLOSE, claim 2, new). Both runner entry points pass the reason through unescaped.**
- Nodes: `test_present_reason_is_escaped[run | run_certificate]`.
- Failure: test_review.py:146. The reason reads `'... Lean was not run. backend off\x1b[31m red\r\nforged line\x00'` with raw ESC, CR, LF and NUL.
- Cause: runner.py:61-62. Only `[:400]` is applied; nothing is escaped. `labelled()` (envelope.py:146-147) copies `refusal.reason` into check_proof's `reason`, `warning_card.message` and `evidence.reason`.
- The checker passes, because format_detail escapes, and the cap holds at every entry point.
- 2e8ff5e1: passes, because that field is not read.

**F3 (LIMIT, (a), new). If `non_path_reason` raises, the error code is dropped.**
- Nodes: `test_raising_reason_attribute_keeps_the_code[checker | run | run_certificate]`.
- Failure: `ValueError: backend probe failed at <drive>:\Users\Jane Doe\...` raised from runner.py:76.
- Cause: `getattr(plan, "non_path_reason", None)` catches only AttributeError. The checker has no catch for it. In check_proof, `labelled()` turns it into G6_E_ENGINE_ERROR with the exception text, path included.
- The bound frozen-dataclass Plan cannot raise here, so this is contrived.
- 2e8ff5e1: fails too, for a different reason: the base leaks Plan.why.

**F4 (LIMIT, (c), pre-existing). check_proof's evidence on an isolation refusal still names paths.**
- Node: `test_check_proof_evidence_on_isolation_refusal_is_path_free`.
- Failure: test_review.py:194 `AssertionError: ['argv', 'executable', 'isolation', 'run_dir']`.
- Causes:
  - runner.py:148 (`run_dir`, which holds the temp path and the `g6-lean-` folder name);
  - runner.py:152 (`argv`, the Lean path) and proof.py:150 (`executable`);
  - runner.py:158 (`isolation` = `confine_record`, which carries Plan.why prose with the paths).
- 2e8ff5e1: fails, and `reason` leaks there as well. Head closed `reason`; the four other fields are unchanged.

## 3. Answers

**(a) The non_path_reason channel.** Non-string, empty, bytes, int and list values all fall back to the interim text, with the code kept and no Plan.why (passes, 15 nodes). Neither `str(plan)` nor `Plan.why` is ever read. The cap holds (5000 control characters stay at 400 or fewer). The gaps are F1, F2 and F3.

**(b) The absent-reason branch.** The interim text and G6_E_ISOLATION_UNAVAILABLE are the same at run, run_certificate and check_certificate. The checker adds only the `runner: \`boundary\`:` prefix. The count is `len(set(read_only))`, a bare integer, and leaks nothing. A bound Plan whose `why` holds drive and POSIX paths gives a path-free refusal (passes, 3 nodes).

**(c) 5c5c72d9 and other places.** The refusal text is clean. Evidence fields are not (F4). I did not reproduce a path in `_execute`'s RUN_FAILED text (runner.py:125, `{exc}` of NotStarted or OSError); see suspicion 1.

**(d) Regressions at 8f9d5691.**

| Suite | Result |
| --- | --- |
| fu2r3 | 16 passed, 2 skipped, 3 xfailed (review 3 F1 closed; F2 strict xfail) |
| fu2r2 | 22 passed, 1 xfailed (E3) |
| fu2_repair3c2 | 19 passed |
| fu2_repair3c3 | 36 passed |
| golden | 46 passed |
| fu2_repair3c | 15 passed |
| checker | 34 passed, 1 xfailed (ruled private-header limit) |

**(e) Claims 4 and 1.** fu2r3 passes at head: the alias, instance, macro and export attacks are refused, and the honest Prelude controls pass. Its F1 nodes now pass (claim 1). fu2r2 keeps E1, E2 and E4 closed. Lead notes d46d9264 and 8f9d5691 change only test marks, and they match their rulings (claim 5).

**(f)** Not separately asked; nothing further.

## 4. Unreproduced suspicions

1. runner.py:125 puts `str(exc)` from a NotStarted or OSError into RUN_FAILED. confine.py:529 includes `why`, and that can name folders.
2. The `isolation` record that run_certificate stores (runner.py:186) is not returned by check_certificate today. Any future caller that surfaces it inherits F4.
3. A `str` subclass with an overridden `__format__` passes the `isinstance` check at runner.py:59. Covered by F1's fix.

## 5. Stopped tests

None stopped. Not rerun this round: earlier fu/p0/p1 suites and tests/lean (no src change touches them beyond runner.py, covered above). No Lean process runs in the review nodes. The brief names a647334d as the "fail on" revision; I ran head 8f9d5691 and base 2e8ff5e1 instead.
