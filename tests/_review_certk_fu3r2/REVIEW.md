# certk-p1-fu3 review 2 (f0849782..63e69219)

Run: `python -X utf8 -B tests/_review_certk_fu3r2/run_review.py --rev REV --suite review` (fu3r1's interface, plus suites `fu3r1`, `lean_fu3_repair2`, `lean_block`, `core_refusals`). No Lean starts: a no-backend Plan under `G6_REQUIRE_ISOLATION=1`; `runner._execute` answers only `--version`. Entries: checker, run, run_certificate, check_proof (three fields), search (each candidate). Rooted inputs are built at run time.

Nodes: 279. 63e69219: 108 fail, 171 pass. f0849782: 185 fail, 94 pass.

## 1. Verdict

**Must-close: yes. F1 and F2 break claim 1.** F3 is limit-eligible.

## 2. Findings

**F1 (MUST-CLOSE). Masking stops at a space in the last component, or at a token delimiter in any component. The rest is shown (75 nodes, all 5 entries).**
- Node: `test_absolute_path_is_never_partially_masked[<form>-<entry>]`. Forms: final-space (backslash, forward, unc, verbatim, posix-root, ideographic, NEL), two-spaces-forward, apostrophe (two forms), parenthesis, comma, semicolon, equals, bracket.
- Failure: `... Lean was not run. cannot read <path> fixturesecret` (from `<drive>\Users\Fixture fixturesecret`). Likewise `<path>'fixturesecret\\.elan` (O'... profile) and `<path> ann fixturesecret/.elan`.
- Cause: trusted.py:83-85 (tokens end at whitespace and at `` `"'()[]{},;=<> ``). trusted.py:70-71 checks only one whitespace-led word, for a separator. `_ROOTED_PATH` (trusted.py:31-33) misses the tail. This contradicts format doc:253. A "First Last" or "O'Brien" profile exposes the surname.
- f0849782: fails all 75.

**F2 (MUST-CLOSE, regression from 782169ba). A double-separator root followed by a spaced component is shown whole, host and share included (17 nodes).**
- Nodes: `test_double_separator_root_is_masked_or_withheld[unc-forward-spaced | unc-mixed-spaced | posix-double-slash-spaced x 5 entries]` and `test_unc_host_and_share_are_never_shown[run | checker]`.
- Failure: `... Lean was not run. cannot read //fixturehost/share/Fixture fixturesecret/bin`.
- Cause: `absolute()` accepts `//host/..`, `/\host\..` and `//srv/..` (trusted.py:55-58). `mask` leaves the token for the fail-closed pass (trusted.py:70-72). That pass cannot match it: trusted.py:33 needs a non-separator after the first slash and its lookbehind rejects the second; `\\\\` needs two backslashes.
- f0849782: the 15 fail (words after the space leak). The 2 host nodes pass, because base masked the token. Exposing the host and share is new.

**F3 (limit-eligible). The withhold pass misses some rooted forms (16 nodes, run and checker).**
- Node: `test_rooted_form_is_masked_or_withheld[dollar-home | percent-var-one-component | dotdot-to-root-posix | dotdot-to-root-windows | cjk-glued-posix-root | cjk-glued-root-relative | filler-glued-posix-root | fullwidth-solidus-user-root x 2]`.
- Failure: `cannot read $home/fixturesecret/.elan` (lower-cased by the assert), `%localappdata%\\fixturesecret`, `../../srv/fixturesecret/bin`, `ダ/srv/fixturesecret/bin`, `／home／fixturesecret`.
- Cause: trusted.py:31-33 has no `$VAR`, and a single component after `%VAR%\` counts as one segment. Its lookbehind skips roots glued to a letter (CJK prose, invisible U+3164) or after `..`. Dot-dot is by design (doc:260). The fullwidth solidus is no separator, but NFKC folds it to `/`.
- f0849782: fails all 16.

## 3. Answers

**(a)** These are withheld or masked (42 controls pass): `%APPDATA%\x\y`, `%HOMEPATH%`, `${HOME}`, file: URIs (single slash, upper case), `..\..\Users`, `\Device\..`, zero-width glue, RTL inside, `\x1c` and U+2028 splits, escaped solidus, quoted spaced paths, `FIXTUR~1`. Bare `/home`, `/Users`, `/HOME`, `/users.`, `\\server` and `X:x` are withheld. `/single`, `/root`, `/tmp`, `/etc`, `/var`, `/private`, a bare drive and `a/b` are kept, which is harmless. Missed: F1-F3. Seven pathological 64K reasons each finish under 20 s; the cap counts whole code points.

**(b)** The order is mask, withhold, escape, cap at the runner (runner.py:63-70), the checker (decode, then `mask_paths=False`), check_proof and search (decode, escape, cap at 300). For hostile reasons (emoji, lone surrogates, RTL, quotes, backslash runs, controls), every copy is ASCII, within its cap, ends on a whole escape and decodes as JSON (20 pass). Nothing is re-exposed.

**(c)** The withheld code always sits beside `[G6_E_ISOLATION_UNAVAILABLE]`, "Lean was not run" and the `g6 doctor` guidance (5 pass). The primary code is kept in reason_code, code and warning_card (3 pass). Registration (1 pass): the code is declared only on completion_certificate as `none`; the corpus matches; there is no LAYERS row; `remedy_for` returns call None; the remedy names no path; the doc names it.

**(d)** refusal.reason, str(refusal), check_proof's reason, warning_card and evidence, the checker detail and every search candidate carry the same masked text, so F1 and F2 reach all of them. The search's top-level reason holds no isolation text. Doctor never reads the reason (src has no reference).
- Claim 2: 6 position-shaped reasons keep the statement at all 5 entries (30 pass), and a legacy refusal keeps it too (3 pass).
- Claim 4: `__getitem__`, `__iter__`, `__str__`, RecursionError and a fake str keep the code and the interim text, with no exception text (25 pass).
- Claim 6: KeyboardInterrupt, SystemExit, GeneratorExit and BaseException raised during masking propagate by identity, with no g6 temp folder and an empty `_MADE` (20 pass).

**(e)** Results at 63e69219:
- fu3r1: 108 passed (64 failed at f0849782).
- fu2r4: 36 passed plus the F4 xfail.
- fu2r3: 16 passed, 2 skipped, 3 xfail.
- fu2r2: 22 passed plus the E3 xfail.
- fu2r1: 24 passed. fu2: 31 passed.
- fu1: 39 passed and the known L1-residual failure.
- p0: 65 passed. p1r3: 32 passed. p1r4: 13 passed.
- lean_fu3_repair1: 63 passed. lean_fu3_repair2: 133 passed.
- core_refusals: 10 passed (1 failed at f0849782).
- golden: 46 passed. checker: 34 passed plus the private xfail.
- fu2_repair2: 55 passed. fu2_repair3c, 3c2 and 3c3: 15, 19 and 36 passed.
- outside_confined: 11 passed plus the ruled xfails.

No verdict path changed. The alias, world-name and allow-list suites pass.

## 4. Unreproduced suspicions

1. A non-ASCII drive letter (`é:/a b/c`) is absolute to PureWindowsPath but invisible to `[A-Za-z]:`, so it would leak like F2. No real drive has one.
2. Any `letter:non-space` or `~` in a compiler detail withholds it whole. That is over-withholding; reason_code is kept.
3. runner.py:84 reads `plan.confinement.read_only` outside the try. The value is bound.

## 5. Stopped tests

None. `lean_block::test_importing_the_package_starts_no_program_and_raises_no_deprecation` fails identically at f0849782 in this harness: the child's pydantic_core import fails. That is environmental.
