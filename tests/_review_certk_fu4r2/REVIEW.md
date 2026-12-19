# Adversarial review 2 of certk-p1-fu4 (915a345f..29487251)

Run: `python -X utf8 -B tests/_review_certk_fu4r2/run_review.py --rev REV --suite review` (fu4r1's harness, with
`fu4r1` added as a prior suite). Base for comparison: 915a345f.

## 1. Verdict

Must-close findings: **YES** (one: F-1, pre-existing at 915a345f, in the F-A/F2 class). It is must-close unless the
lead rules that "letter or digit" in the 12-12 ruling means any Unicode letter or digit, in which case it is a limit
and the verdict is no. Repair 2's three claims hold for everything else tested.

## 2. Findings

### F-1: a spaced rooted path glued to a non-ASCII letter or digit is shown whole

- Test: `test_review.py::test_spaced_root_after_non_ascii_letter_or_digit_is_hidden[<case>-<entry>]`, 8 cases x 5
  entries, all 40 fail at 29487251 (checker, run, run_certificate, check_proof, search). Cases: `\u00e9/Shared Files/S/bin`,
  decomposed `e\u0301/...` (NFKC composes it to `\u00e9`), `\u03a9/...`, Arabic-Indic `\u0663/Shared Files/S/x`, CJK
  `\u8aad\u3081\u307e\u305b\u3093/Shared Files/S/bin` (Japanese has no word spaces), Thai, micro sign (NFKC to Greek mu),
  and the backslash form `\u00e9{B}Program Files{B}S{B}bin`.
- Failure line (run): `AssertionError: [G6_E_ISOLATION_UNAVAILABLE] 1 read-only folders requested; <path> names
  withheld. Lean was not run. cannot read \u00e9/Shared Files/fixturesecret/bin`. Search shows
  `cannot read \u00e9\\Program Files\\fixturesecret\\bin`.
- Cause: `src/g6/completion_certificate/trusted.py:134` treats the character before a single separator as part of a
  component when `str.isalnum()` holds, which is true for every Unicode letter and digit. The exact root alternative
  (`trusted.py:40`) uses an ASCII-only look-behind `(?<![A-Za-z0-9_./\\-])`, so after the SAME character the unspaced
  twin IS masked (`test_control_unspaced_twin_after_non_ascii_is_hidden`, 9 pass): `\u00e9/srv/S/bin` -> `\u00e9<path>`.
  A spaced first component matches neither rule; the residual `_ROOTED_PATH` (`trusted.py:34-37`) has no general
  single-separator form, so nothing masks or withholds.
- Base 915a345f: the same 40 nodes fail (pre-existing; the pending rule there needed whitespace or a quote). Not
  introduced by repair 2, but not closed by it either.
- Ruling fit: the lead's text says "a letter, digit, `_`, `.`, `~`, `-`" without saying ASCII. Read as Unicode, the
  code follows the letter of the ruling, and this is the ruled behaviour for any relative path (`a/Shared Files/S/bin`
  is also shown, and so is its unspaced twin). But for non-ASCII characters the code's two rules disagree: the exact
  rule treats the character as a token start and masks the unspaced path, the tentative rule does not, so whether the
  secret is shown depends only on a space in the first component (the F2/F-A class). I report it as must-close under
  the lead principle (under-masking leaks a name; over-masking costs nothing): the one-line closure is to use the same
  ASCII set as `trusted.py:40` (`value[index-1].isascii() and value[index-1].isalnum()`). If the lead rules "letter"
  means any Unicode letter, this becomes a limit and the verdict is no.


## 3. Answers to (a)-(e)

Results through this runner: 29487251 40 failed / 247 passed (all 40 are F-1); 915a345f 179 failed / 108 passed
(F-1's 40, plus the classes repair 2 closes: NFKC punctuation, combining marks, code/newline after a punctuation root,
whole-escape cut, folder-count bound).

(a) Non-ASCII letters and digits. `\u00e9/Shared Files/S/bin` and `\u0663/Shared Files/S/x` are LEAKED at every entry
(F-1), as are Greek, CJK, Thai, micro sign (NFKC to mu) and the backslash form. Their unspaced twins are masked
(9 pass). Characters that NFKC maps to ASCII letters or digits (superscript 3, Roman numeral VIII, feminine ordinal
a, modifier h) become ASCII and are then treated like `a/Shared Files/S/bin`, which the ruling leaves visible as a
relative path (its unspaced twin is shown too, so the two rules agree there). A combining mark breaks nothing in the
safe direction: a precomposable `e\u0301` composes to `\u00e9` (and leaks with F-1), but an uncomposable mark
(`q\u0301`), a mark right after `(`, a variation selector, or a Devanagari spacing mark is not isalnum, so it starts
the tentative root and the path is masked (`test_combining_mark_before_separator_still_starts_the_root`, 12 pass;
all 12 fail at 915a345f).

(b) NFKC punctuation. Fullwidth `( [ = , !`, small `(`, fullwidth solidus or reverse solidus as the first separator,
fullwidth colon after a word (becomes a drive form), fullwidth tilde (becomes a home root), zero-width and soft hyphen
after `(` (Cf, stripped), Unicode hyphen U+2010 and minus U+2212 (not mapped into `-`, so they start the root): all 70
nodes pass at 29487251 (`test_nfkc_punctuation_before_separator_is_hidden`); 60 fail at 915a345f. Characters NFKC
maps INTO the allowed set (fullwidth `. _ - ~`, one-dot leader) become the ASCII character and behave exactly like it.

(c) Over-masking. `(/single)`, `LEAN_PATH=/single; ...`, `(a+b)/2 kept`, `'/single' then more`, a bracketed code
before or inside a punctuation root, a newline ending the root, a drive or UNC root inside the confirmed span (masked
with it to the field end, not withheld), and a withheld field followed by a punctuation root: code, statement, guidance
(when withheld) and the lone words stay (`test_widened_token_start_keeps_code_statement_guidance_and_lone_words`,
50 pass; 15 fail at 915a345f, where the code-before, code-inside and newline cases leak the spaced path). Every prior suite listed in (e) passes, so no earlier pin's visible text, code, statement or guidance is
lost. Expected over-masking (not a finding): Lean text such as `(a+b)/2/k` is now masked from `/2`.

(d) `search._cap_reason` keeps a prefix that ends on a whole escape at every budget 0..len over a mixed escaped text
(backslash, quote, `\u00e9`, surrogate pairs, control escapes, `\uffff`) and is maximal
(`test_cap_reason_cuts_only_at_whole_escapes_at_every_budget`, pass; fails at 915a345f, where the name does not exist).
Through `search._prove` with a stand-in check returning a 300+ character escaped non-isolation reason at 13 offsets x
5 tails, no candidate reason ends mid-escape or splits a pair (65 pass; 36 fail at 915a345f with the raw `[:300]`).
Folder count: 0, 999_999_999, 1_000_000_000, 2**64, 10**5000, -1, True and None, each with absent, withheld, 5000-char,
300-code and 3000-astral reasons: `isolation_reason`, `runner_detail` and search's 300 re-cap keep the code, "Lean was
not run" and (when withheld or absent) the guidance, within cap, with no exception (40 pass). At 915a345f the 15
out-of-bound count nodes fail (10**5000 raises ValueError from int-to-str; 1_000_000_000 and 2**64 are printed).

(e) Regression at 29487251: fu4r1 224 passed, fu3r3 244 passed, fu3r2 279 passed, fu3r1 108 passed, fu2r4 rc 0 (36 passed, 1 xfailed in 0.80s),
fu2r3 rc 0 (16 passed, 2 skipped, 3 xfailed in 93.59s (0:01:33)). The xfails are the ruled strict limits listed in fu4r1's prompt; the 2 skips are fu2r3 kernel-world cases that skip by design when Lean itself refuses the input.


## 4. Unreproduced suspicions

- `search._cap_reason` (`search.py:151-161`) on MALFORMED escape text (`\u12` with fewer than 4 hex digits) matches
  `\u` as a two-character unit and can end on `\u`. Every reason it sees comes from format_detail and is well-formed,
  so not reachable; not reported.
- Over-masking of Lean diagnostics: `(a+b)/2/k` or `f(x)/y/z` in compiler text is now masked from the first `/`. The
  lead principle says this costs nothing; no prior pin depends on such text (all prior suites pass).
- A home root (`~`) inside a confirmed span withholds the field, but a drive or UNC root inside it is only masked with
  it; no secret is shown either way (the drive/UNC cases in (c) pass).

## 5. Stopped tests

None. No test needs Lean or an isolation backend (every entry test is refused before Lean starts; the search cap
test uses a stand-in check). All runs used fresh temp homes under runs/ and `git archive` snapshots, deleted at the
end.
