# Adversarial review 1 of certk-p1-fu4 (c1a1b32e..915a345f)

Run: `python -X utf8 -B tests/_review_certk_fu4r1/run_review.py --rev REV --suite review` (fu3r3's harness, with
`fu3r3` added as a prior suite). Results: 915a345f 35 failed / 189 passed (all 35 are F-A); c1a1b32e 110 failed /
114 passed (F-A 35, plus review 3's F2 and F3 classes, which 915a345f closes).

## 1. Verdict

Must-close findings: **YES** (one: F-A).

## 2. Findings

### F-A (must-close): a rooted path whose first component holds a space is shown whole when glued to punctuation

- Test: `test_review.py::test_spaced_root_after_punctuation_is_hidden[<case>-<entry>]`, 7 cases x 5 entries, all 35
  fail (checker, run, run_certificate, check_proof, search). Cases: `(/Shared Files/S/bin)`, `({B}Program Files{B}S{B}bin)`,
  `LEAN_PATH=/Shared Files/S/lib`, `[/Shared Files/S/bin]`, `<{B}Documents and Settings{B}S{B}x>`,
  `a,/Shared Files/S/bin`, `!USERPROFILE!{B}Fixture S{B}bin`.
- Failure line (run): `AssertionError: [G6_E_ISOLATION_UNAVAILABLE] 1 read-only folders requested; <path> names
  withheld. Lean was not run. cannot read (/Shared Files/fixturesecret/bin)`.
- Cause: `src/g6/completion_certificate/trusted.py:134` makes a single separator tentative only when the character
  before it is whitespace or a quote. After `( [ < = , ! | ; @ { -` it is not; the exact root at `trusted.py:40`
  (`[^\s/\\]+`) cannot match a spaced first component; the residual `_ROOTED_PATH` (`trusted.py:34-37`) has no
  single-separator form except `/users` and `/home`. Nothing masks or withholds.
- The unspaced twin after the same punctuation IS masked
  (`test_control_unspaced_root_after_punctuation_is_hidden`, 9 pass), and the design doc (lines 260-265) says POSIX
  paths with at least two segments are masked. This is review 3's F2 class reached through punctuation; the doc's
  own token-start definition (line 264) is the narrowing that lets it through.
- c1a1b32e: fails all 35 too (pre-existing in the F2 class, not closed by this repair).
- Must-close: under-masking leaks a multi-segment path (claim 2); no ruling allows it.

## 3. Answers to the named points

(a) F2 narrowing. With whitespace or a quote before the first separator, every hidden later separator still confirms
the root: zero-width (Cf) glue, fullwidth solidus, small reverse solidus (NFKC), a code bracket, a closing quote glued
to the separator, an apostrophe or backtick inside the first component, U+2028, tab and NBSP before the root
(`test_hidden_later_separator_still_confirms_the_root`, 50 pass; all 50 fail on c1a1b32e). A field split by newline
or a closing quote at a boundary leaves only the ruled lone first component visible. The leak is F-A: when the
separator is glued to punctuation, no span starts at all.

(b) Pending root skipping quotes only over-masks. `/single 'a' "b"`, `'/single'`, `/single [G6_E_X]`, `/single` then a
newline path, and `'/single'` then a path keep `/single`, the primary code and the statement with no secret
(`test_pending_root_keeps_lone_word_code_statement`, 25 pass). A pending root followed by a home, drive, UNC, 8.3 or
`$HOME` root masks or withholds from `/single` on; the code, statement and (when withheld) guidance stay
(`test_pending_root_then_real_root_keeps_statement_and_guidance`, 25 pass). Fu3r3's runner passes 244/244 on 915a345f.

(c) L1 lifting. Code-then-text and text-then-code in one component, a space inside the bracket, nested brackets,
fullwidth brackets with lowercase text, a withheld field and an escape-shaped tail carry no neighbouring path text
(`test_lifted_codes_carry_no_path_text`, 35 pass). Only `[G6_[A-Z0-9_]+]` itself is lifted (note: the pattern
accepts `G6_`, not only `G6_E_`; within the ruled L1 limit).

(d) F3 extremes. 60 masked lines with 120 distinct codes, a 5000-character code, 400 repeats, 80 free codes before
the path, 3000 `é`, 2000 astral characters, the guidance repeated 30 times in the reason, 200 literal withheld
codes, and input over RAW_DETAIL_CAP: at every entry, including search's 300 cap, the primary code, "Lean was not
run", the withheld code and the guidance survive, with no half escape before the guidance
(`test_extreme_codes_never_cut_code_statement_or_guidance`, 45 pass; 25 fail on c1a1b32e).

Order of operations (NFKC, Cf strip, position, setting, mask, withhold, lift, escape, cap): no test showed escaping
or the cap re-exposing path text; masking happens before any escape, and the isolation passes re-escape decoded
text with masking off, so nothing is unmasked by decoding.

Regression (claim 4) on 915a345f through this runner: fu3r3 244 passed; fu3r2, fu3r1 and fu2r4 exit 0, no
failures (fu2r4's one strict xfail is the ruled F4 limit); fu2r3 exit 0, no failures (3 strict xfails, ruled). KeyboardInterrupt/SystemExit
propagation is covered by those earlier pins, which pass; I added no new test for it.

## 4. Unreproduced suspicions

- A closing quote followed by punctuation (`'.`, `',`) never ends the field (`trusted.py:100-101` checks only
  whitespace or end), and U+2028 is not a field end: over-masking only (limit), no code, statement or guidance lost
  in any test.
- `isolation_reason` (`runner.py:60`) does not bound the folder-count text; an absurd count would push the statement
  past the cap. Folder counts come from G6's own plan, so not reported.
- `search.py:239` caps non-isolation reasons with raw `[:300]`, which can split an escape; outside this diff and not
  reachable without Lean running, so not tested.

## 5. Stopped tests

None. No isolation backend is needed (every test refuses before Lean starts).
