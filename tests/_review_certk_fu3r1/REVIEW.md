# certk-p1-fu3 review 1 (9f4ccaf5..c5932e64)

Run: `python -X utf8 -B tests/_review_certk_fu3r1/run_review.py --rev REV --suite review` (fu2r4's interface; new suites `fu2r4`, `lean_fu3_repair1`). No Lean process starts: a no-backend Plan under `G6_REQUIRE_ISOLATION=1`; `runner._execute` answers only `--version`. Entry points: checker, run, run_certificate, check_proof (the real `proof.check_proof`, which covers reason, warning_card.message and evidence.reason).

Review nodes: 108. On c5932e64, 64 fail and 44 pass. On 9f4ccaf5, 85 fail and 23 pass.

## 1. Verdict

**Must-close: yes, F1 (claim 1).** F2 to F4 are new but small; the lead may rule them limits. Like fu2r4 F1, none is reachable until the held `Plan.non_path_reason` hunk is issued.

## 2. Findings

**F1 (MUST-CLOSE, claim 1). The masker misses common absolute-path forms at every entry point (54 nodes).**
- `test_spaced_absolute_path_is_masked[posix-space | drive-forward-slash-space | mixed-separators-space | verbatim-prefix-space | unc-space | posix-nbsp x 4 entries]` (24 nodes). Example failure: `... cannot read <path> fixturesecret/.elan/toolchains`. Only the backslash drive form handles spaces. For `/home/<a b>/..`, `<drive>:/Users/A B/..`, `<drive>:\Users\A B/..`, `\\?\C:\..\A B\..` and `\\host\share\A B\..`, everything after the first space leaks. NBSP is `\s`, so it splits the same way.
- `test_glued_absolute_path_is_masked[colon-label-drive | colon-label-posix | file-uri | root-relative | bidi-mark-glued | guillemet-glued x 4]` (24 nodes). The whole path leaks, e.g. `cannot read folder:<drive>:\\Users\\fixturesecret\\.elan`, `file:///<drive>:/Users/...` or `\\Users\\...`. Cause: a non-delimiter character in front of the path (`:`, a scheme, U+202A or U+00AB) makes it one token, and that token is not absolute.
- `test_user_naming_forms_are_masked[env-var-drive | drive-relative | tilde-user x run, checker]` (6 nodes): `%HOMEDRIVE%\Users\x`, `C:Users\x` and `~user`. This group is borderline (limit-eligible).
- Cause: trusted.py:42-45 (`absolute()` accepts only PureWindowsPath-absolute, `/a/b` or `~/`) and trusted.py:57-59 (only the `[A-Za-z]:\\` alternative spans spaces, and it must start the token).
- 9f4ccaf5: fails, because nothing was masked there.

**F2 (limit, new). The checker's detail loses "[G6_E_ISOLATION_UNAVAILABLE] ... Lean was not run" (spec, completion_certificate_format.md:258).**
- Node: `test_every_copy_keeps_the_isolation_statement[checker]`. Failure: `AssertionError: runner: \`boundary\`: tail` for the reason `probe x:1:2:y:3:4: tail`.
- Cause: the runner strips one `file:line:column:` field. trusted.py:104 now sends the decoded whole message to `format_detail(mask_paths=True)`, and trusted.py:87 strips a second position from the start of the whole message. That removes the code tag and the prefix. reason_code is kept.
- 9f4ccaf5: passes, so 9f99619d introduced it.

**F3 (limit, new, (b)/(d)). The search cuts escaped reasons mid-escape.**
- Node: `test_search_candidate_reasons_have_no_half_escape`. Failure: `[(0, 'u0001\\u0001\\'), (2, '1\\u0001\\u000'), ...]`.
- Cause: search.py:231 `result.reason[:300]` cuts the now-escaped runner text, so 5 of the 6 alignments end in a partial `\uXXXX` or a lone `\`. No path is exposed.
- 9f4ccaf5: passes (the reason was not escaped there).

**F4 (limit, (c); same class as fu2r4 F3). A reason object whose truth test raises drops the code and leaks the exception text.**
- Nodes: `test_reason_object_that_raises_keeps_code_and_interim[__bool__ | __len__ x 4]` (8 nodes).
- Failures: `escaped the entry point: ValueError: probe failed at <drive>:\Users\fixturesecret\.elan` (checker, run, run_certificate). check_proof gives `G6_E_LEAN_ENGINE_ERROR` with that text.
- Cause: runner.py:61 `isinstance(...) and non_path_reason` runs outside the try at runner.py:79-82 (inside `IsolationRefusal.__init__`, runner.py:72). The checker catches only `Refusal`/`_Refused`.
- 9f4ccaf5: fails.
- Contrived: it needs a `str` subclass from the bound producer.

## 3. Answers

**(a)** Masked correctly: 8.3 names, `\\.\` without spaces, `~x/...`, a tab inside a backslash folder, quoted POSIX paths with spaces, and Lean positions (control nodes, 20 pass). Missed: F1. RTL and other non-ASCII text is escaped to `\uXXXX`, so there is no visual spoofing. A cut never splits a mask token into path text, because the cap runs after masking. Run time is linear: a reason of about 2.4M characters masks in under 30 s (node passes; about 4 s per million quote-heavy characters). The reason is not capped before masking.

**(b)** The order is mask, then escape, then cap, at the runner (runner.py:63-65) and in the checker (decode, re-mask, escape, cap). Neither the cap nor escaping re-exposes a path, and no unit is split: non-ASCII, emoji and lone-surrogate reasons stay at 400 or fewer ASCII characters at all 4 entries. Defects: F2 (double position strip) and F3 (the search's second cap).

**(c)** Exception subclasses whose `__str__`/`__repr__` raise are caught and never stringified (4 pass). KeyboardInterrupt, SystemExit and GeneratorExit propagate by identity from all 4 entries. They leave no `g6*` temp folder and an empty `confine._MADE` (12 pass). run()'s caller-supplied `record` already holds run_dir/argv/isolation before the refusal, but that is pre-existing (F4 limit). Gap: F4 above.

**(d)** refusal.reason, `str(refusal)`, check_proof's reason/warning_card.message/evidence.reason and check_certificate's detail all carry the same masked text (F1 applies to all of them). Search: F3. `IsolationRefusal.non_path_reason` keeps the raw value on the exception object, but no surface reads it. Doctor output not exercised.

**(e)** At c5932e64: lean_fu3_repair1 63 passed. fu2r4: 36 passed plus F4 xfail. fu2r3: 16 passed, 5 skipped or xfail (alias, instance, macro and export attacks refused; Prelude controls pass). fu2r2: 22 passed plus E3 xfail. fu2r1: 24 passed. golden: 46 passed. checker: 34 passed plus the private-header xfail. fu2_repair3c, 3c2 and 3c3: 15, 19 and 36 passed. outside_confined: 11 passed, 4 skipped or xfail. fu1: 39 passed and 1 failed (the known L1-residual). Lead notes 9305b1de and c5932e64 change tests only and match the 2026-12-10 rulings (claim 5).

## 4. Unreproduced suspicions

1. `_isolation_refusal` reads `plan.confinement.read_only` outside the try (runner.py:78). A raising confinement would drop the code, but that value is bound and not attacker-shaped.
2. A reason in the tens of megabytes is masked uncapped (seconds per MB). It could stall a refusal.

## 5. Stopped tests

None. Every node ran; nothing hit WinError 5, an ACL problem or the 300 s limit.
