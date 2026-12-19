# certk-p1-fu4 review 3 (29487251..fcb8b465)

Reviewer: Opus, adversarial. Harness: tests/_review_certk_fu4r3/run_review.py (copy of fu4r2's, fu4r2 added as a prior suite).
Tests: tests/_review_certk_fu4r3/test_review.py. Every claim below is backed by a node run at fcb8b465 and 29487251.

## 1. Verdict

Must-close: NO. fu4r2 F-1 is closed at every entry. Three failing groups remain (F-1..F-3 below); all three show
only a relative-looking token after NFKC, which docs/design/completion_certificate_format.md:263-266 and :288 leave
visible ("after NFKC"; "as do relative slash words"), every one fails identically at the base 29487251 (not a
regression), and no current src producer sets Plan.non_path_reason (the bound hunk is held), so none is an exposed
secret path in a realistic message today. All are classified limit. F-3 is the one the lead may want to rule on.

## 2. Findings

Results (run outputs deleted after the review; rerun with run_review.py --rev REV --suite review) (175 nodes; head 100 failed / 75 passed,
base 125 failed / 50 passed; the 25 base-only failures are fu4r2 F-1's closed route, see 3(a)/(b)).
Each failure is the same assertion, test_review.py:113 (`assert leaked not in text.lower()`), reached from the line
given, at all 5 entries (checker, run, run_certificate, check_proof, search). Cause for all three: the look-behind at
src/g6/completion_certificate/trusted.py:134-135 (component character before a single separator), applied after NFKC
at trusted.py:54; the residual _ROOTED_PATH (trusted.py:34-37) has no general single-separator form.

### F-1 (limit): characters NFKC folds INTO an ASCII letter or digit before a spaced root
- Node: `::test_nfkc_folded_ascii_before_spaced_root_is_hidden[<case>-<entry>]`, 9 cases x 5 entries = 45 FAILED at
  fcb8b465 (test_review.py:141 -> :113). Cases: fullwidth A, fullwidth 1, superscript 2, ligature fi, Kelvin sign,
  math bold A, Roman numeral I, fullwidth A with backslashes, CJK + fullwidth a.
- Failure (run): `... Lean was not run. cannot read A/Shared Files/fixturesecret/bin`.
- Base 29487251: the same 45 FAIL.
- Class: limit. The folded text is byte-identical to F-2's ASCII input; the doc says the test is "after NFKC". The
  inputs are contrived (no OS error writes a fullwidth letter glued to a path).

### F-2 (limit): an ASCII letter, digit, `_` or word glued to a spaced root
- Node: `::test_ascii_glued_spaced_root_is_hidden[<case>-<entry>]`, 7 cases x 5 = 35 FAILED at fcb8b465
  (test_review.py:162 -> :113). Cases: `a/Shared Files/S/bin`, `file/Shared Files/S/bin`, `exit status 2/Shared
  Files/S/bin`, `_/...`, `a\Program Files\S\bin`, mixed `a/Shared Files\S/bin`, `x` + fullwidth slash.
- Failure (run): `... Lean was not run. cannot read a/Shared Files/fixturesecret/bin`.
- Base: the same 35 FAIL.
- Class: limit (ruled visible relative-looking token). The SECRET component IS exposed, and every later component
  too: the whole tail after the glued character is shown. Realism is low: a real absolute path needs a root, and the
  realistic roots glued to text (`X:`, UNC, `/Users`, `/home`, `~`, `$VAR`, `%VAR%`, `file:`) are caught by the
  residual pass; a glued `/Shared Files`, `/srv`, `/opt` or `/Volumes` root would need a formatting bug (missing
  space) in the backend's message.

### F-3 (limit; lead may want to rule): a left-elided path (`...` or U+2026, NFKC `...`)
- Node: `::test_left_elided_root_is_hidden[<case>-<entry>]`, 4 cases x 5 = 20 FAILED at fcb8b465
  (test_review.py:182 -> :113). Cases: `.../srv/S/bin` (unspaced), `.../Shared Files/S/bin`, U+2026 `/Shared Files/S/bin`,
  `...\Program Files\S\bin`.
- Failure (run): `... Lean was not run. cannot read .../srv/fixturesecret/bin`.
- Base: the same 20 FAIL.
- Cause detail: `.` is a component character at trusted.py:135, and is excluded by the exact-root look-behind
  (trusted.py:40) and by the `..` residual's look-behind (trusted.py:37), so `...` followed by a separator is neither
  a root nor a parent traversal.
- Class: limit. Unlike F-1/F-2 the token is not relative in meaning: `...`/`…` is the usual left-elision of an
  ABSOLUTE path, so the shown tail is a real multi-segment absolute path minus its root. It is not must-close because
  OS and sandbox errors print whole paths, not elided ones, and no src producer sets non_path_reason today. If the
  lead wants it closed, the narrow fix is to treat a run of three or more dots (after NFKC) before a single separator
  as a token start.

## 3. Answers to (a)-(d)

(a) Routes still open after the ASCII rule (all tested, all 5 entries):
- NFKC INTO ASCII alnum before a separator (fullwidth letters/digits, superscripts, ligatures, Kelvin, math
  alphanumerics, Roman numerals): OPEN, F-1. After NFKC they are the ASCII letter, so they are exactly F-2.
- ASCII letter glued to a spaced root (`a/Shared Files/S/x`): OPEN, F-2. The secret component and every later
  component are shown, not only a relative-looking first token. Realistic only through a missing-space formatting
  bug in a backend message whose root is not one the residual pass names (`/Users`, `/home`, drive, UNC, `~`,
  `$VAR`, `%VAR%`, `file:`), e.g. `/Shared Files`, `/srv`, `/opt`, `/Volumes`.
- Mixed separators: CLOSED when the token start is a non-component character
  (`test_closed_routes_stay_hidden[mixed-separators-token-start|mixed-separators-after-e-acute]` pass at head; the
  e-acute one fails at base). Open only in F-2's form (`a/Shared Files\S/bin`), same cause.
- Combining mark after an ASCII letter: CLOSED. Composing (`e`+U+0301, `a`+U+0300) and non-composing (`q`+U+0301,
  `x`+U+0323, `q`+U+0301 with backslashes) all pass at head; the composing ones fail at base.
  A zero-width (Cf) character after an ASCII letter is stripped first and so behaves as F-2 (probe only).
- Additional open route: left-elided paths, F-3 (`...`, U+2026, fullwidth dots, which NFKC folds to `...`).

(b) Over-masking: none found. `test_ascii_rule_keeps_code_statement_guidance_and_lone_words` (6 cases x 5) passes at
head: a non-ASCII or fullwidth letter before a lone `/single` keeps it visible, a Greek division chain keeps its
surrounding text, and a bracketed code and the next line after a non-ASCII-led masked span stay visible, with the
primary code and "Lean was not run" at every entry. The guidance appears only for a withheld field; fu4r2's OVER
pins (including withheld-before-punct-root with GUIDANCE) all pass in the fu4r2 regression run. Every earlier pin
passes in (c).

(c) Regression at fcb8b465 (run_review.py --suite <s>, fresh homes, snapshot):
all rc 0. fu4r2 287 passed (review 2's tests, unrestated: closed); fu4r1 224 passed; fu3r3 244 passed;
fu3r2 279 passed; fu3r1 108 passed; fu2r4 36 passed + 1 strict xfail (ruled fu2r4 F4); fu2r3 16 passed + 3 strict
xfail (ruled limits) + 2 by-design kernel skips. No head regression.

(d) Classification: F-1 limit (contrived; ruled visible after NFKC). F-2 limit (ruled visible relative-looking
token; exposes the secret, low realism). F-3 limit (pre-existing at base, documented `.` component character; the
nearest to must-close, since an elided absolute path is not relative in meaning; no current producer). Must-close:
none.

## 4. Unreproduced suspicions

- Direct _mask_paths probes (not entry tests, not counted): U+2024 one-dot leader -> `./Shared Files/S/bin` shown
  and fullwidth `．．．/srv/S/bin` -> `.../srv/S/bin` shown (both fold into F-2/F-3 classes); U+2100 (a/c) folds to a
  glued `a/c` token (F-2 class). Quote, backtick, newline and Cf inside a non-ASCII-led spaced root, a doubled
  combining mark, and U+2025 two-dot leader (withheld) were all masked or withheld.
- No route found where a character outside the ASCII component set, after NFKC, still leaves a spaced root visible.

## 5. Stopped tests

None. Every run finished inside its limit (review suite about 2 s per revision). One first run at 29487251 did not
start (wrong working folder) and was rerun; a first head run failed 20 over-masking nodes because my test expected
the `g6 doctor` guidance on non-withheld fields; the expectation was corrected (guidance is only appended to a
withheld field) and the suite rerun at both revisions; the results above are from the rerun.
