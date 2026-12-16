# certk-p1-fu3 review 3 (87beba2d..02848f98)

Run: `python -X utf8 -B tests/_review_certk_fu3r3/run_review.py --rev REV --suite review` (fu3r2's interface, plus suites `fu3r2` and `lean_fu3_repair3`). No Lean starts: the Plan has no backend under `G6_REQUIRE_ISOLATION=1`, and `runner._execute` answers only `--version`. Entries: checker, run, run_certificate, check_proof (three fields), search (each candidate). Rooted inputs are built at run time. Nodes: 244. 02848f98: 112 fail. 87beba2d: 101 fail.

## 1. Verdict

**Must-close: yes (F1-F4).** L1 and L2 are limit-eligible.

## 2. Findings

**F1 (MUST-CLOSE). A same-kind quote inside a path component ends the field. The rest of the path is shown (35 nodes, all 5 entries).**
- Node: `test_quote_inside_a_component_does_not_end_the_field[<form>-<entry>]`. Forms: quoted apostrophe with backslash, forward, posix and unc paths; a stray earlier opener (`since '90s: ... O'fixturesecret`); a fullwidth apostrophe; a backtick inside a component.
- Failure: `Lean was not run. error: '<path>'fixturesecret\\Proof.lean' not found`.
- Cause: trusted.py:72 ends the span at any later `quote` character. The opener rule (trusted.py:86-87) refuses a quote that follows a letter, but no matching rule applies to the closer. Review 2 named this O'Brien case; here it is quoted, which is the usual form of a path in a message.
- 87beba2d fails 30. The 5 fullwidth nodes pass at base, so they are new: the NFKC step at trusted.py:50 creates the apostrophe.

**F2 (MUST-CLOSE). A rooted path whose first component holds a space is never seen as rooted (20 nodes).**
- Node: `test_rooted_path_with_a_spaced_first_component_is_hidden[...]`. Forms: `/Fixture fixturesecret/bin`, `/Shared Files/...`, `\Documents and Settings\<user>\...`, `\Program Files\...`.
- Failure: `cannot read \\Documents and Settings\\fixturesecret\\Application Data`.
- Cause: the root at trusted.py:37 needs `[^\s/\\]+` and then a separator. The residual check (trusted.py:31-34) has no single-separator form except /users and /home. This contradicts doc:253-256.
- 87beba2d fails all 20 (pre-existing).

**F3 (MUST-CLOSE, regression). A withheld field drops the `g6 doctor` guidance (15 nodes, all 5 entries).**
- Node: `test_withheld_field_keeps_the_guidance_under_every_cap[twelve-codes | one-long-code | repeated-primary-code]`.
- Failure: `assert 'g6 doctor' in '[G6_E_ISOLATION_UNAVAILABLE] ... [G6_E_SYNTHETIC_07] [G6_E_SYNTHETIC_08] [G6`.
- Cause: trusted.py:100 (with :62) adds every G6 code in the field after WITHHELD_FIELD. Codes of any length are kept, and repeats are not removed. runner.py:66-67 then adds the guidance after them. The caps at runner.py:70, search.py:237 (300) and trusted.py:134/145 cut the guidance. The primary code and the statement survive.
- 87beba2d passes all 15 (it returned WITHHELD_FIELD alone).

**F4 (MUST-CLOSE, regression). The stem of an 8.3 short name is shown when it holds a legal non-word character (30 nodes).**
- Node: `test_short_name_stem_is_never_shown[parenthesis | ampersand | apostrophe | exclamation | zero-width | soft-hyphen]`.
- Failure: `cannot read FIX&<path>`, `FIXSE(<path>`, `FIX'<path>`.
- Cause: the rule at trusted.py:38 (`(?<![\w.~\-])[\w.-]+~`) matches only the last run of word characters. The home rule then starts the span at the `~`. Windows keeps `( ) & ' !` in short names ("Smith (John)" becomes SMITH(~1).
- 87beba2d fails only the 5 parenthesis nodes. It withheld any `~`, so the other 25 are new.

**L1 (limit, regression). Path text shaped like a code is lifted out of the mask (9 nodes).**
- Node: `test_path_component_is_not_lifted_as_a_code[masked | withheld | glued]`.
- Failure: `<path> [G6_E_FIXTURESECRET]`.
- Cause: trusted.py:62 runs `_G6_CODE.findall` (trusted.py:29, unanchored) over the masked span.
- 87beba2d passes. A folder name of this shape is contrived.

**L2 (limit, regression).** `FIXTUR~1` + U+200B + `\fixturesecret` is shown whole (3 nodes, `test_claimed_short_name_forms_hide_the_stem_and_tail[zero-width-after-tilde]`). trusted.py:38 needs the separator directly after the name. 87beba2d withheld it.

## 3. Answers

**(a)** `test_home_after_exact_root_leaks_nothing_in_the_whole_reply` passes all 50 nodes (10 forms x 5 entries). Forms: repair 3's own form, `~/`, `~\`, bare `~`, home in the middle, UNC, posix, quoted, NFKC `～`, and a trailing code. The whole serialised reply was checked: checker dict, check_proof and search model_dump, and the refusal's code, reason, str and keep. No secret, `Fixture`, host, drive, `data\` or `/srv/` appears. `[G6_E_ISOLATION_UNAVAILABLE]` comes before WITHHELD, and the statement and guidance are present. F3 and L1 are the exceptions (codes in the field).

**(b)** The plain, double-backslash, `.DIR`, hyphen-dot, fullwidth `～＼`, all three quote kinds, inside-drive and after-paren forms, plus ZWSP after a token-start `~`, all mask with no leak (39 pass). Leaks: F4 (stems with `( & ' !`, ZWSP or soft hyphen) and L2. Tilde words with no separator (`FIXTUR~1`, `a~b`, `x~`, `v1.0~rc1`) stay as written (6 pass), as ruled. A bare `FIXTUR~1` therefore shows the short name.

**(c)** `test_withheld_reply_keeps_primary_code_first_class` passes 5 nodes. It checks reason_code, Refusal.code, check_proof code and warning_card code, evidence and search candidate codes. Each is the primary code, never WITHHELD. The primary code comes first in refusal.reason, str, check_proof reason, warning_card.message, evidence.reason and the check_certificate detail. Doctor never reads or masks the reason (1 pass). Registration matches across inventory, corpus, remedy (call None, no path) and doc (1 pass). F3 is the only break: the guidance goes, the code does not.

**Order (NFKC, mask, withhold, escape, cap).** For NFKC-expanding, emoji, controls, accents and backslash runs, every copy is ASCII, within its cap, whole-escaped, JSON-valid and path-free (25 pass). Five pathological inputs, including U+FDFA x 65,536 (18x NFKC growth), each finish under 20 s. Escaping and the cap re-expose nothing. The cap only cuts the guidance (F3).

**Claim 2.** The 20 restated pins are 8+1 in fu2_repair2, 3 in fu3_repair1 and 8 in fu3_repair2. Each keeps its prefix, the placeholder and its path-absence checks. The diff changes no other assertion.

**Regressions at 02848f98:**
- fu3r2: 279 passed, unrestated.
- lean_fu3_repair1/2/3: 63, 133 and 181 passed.
- fu2_repair2: 55 passed. fu3r1: 108 passed.
- fu2r4: 36 passed + F4 xfail. fu2r3: 16 passed, 2 skipped, 3 xfail. fu2r2: 22 passed + E3 xfail. fu2r1: 24 passed. fu2: 31 passed.
- fu1: 39 passed + the known L1-residual failure.
- p1r1: 31 passed. p1r2: 46. p1r3: 32. p1r4: 13. p0: 65. p0r2: 152. p0r3: 24. p0r4: 13.
- checker: 34 passed + the private xfail. golden: 46. core_refusals: 10. fu2_repair3c3: 36.
- outside_confined: 11 passed, 2 skipped, 2 xfail.

These suites cover the alias, world-name and collectAxioms/native allow-list attacks; all pass. Claim 4's stop-signal and raising-reason nodes (in fu3r2) pass.

## 4. Unreproduced suspicions

1. Division and fraction slashes (U+2215, U+2044) survive NFKC, so they never form roots. They are not real separators.
2. If a reader decodes `~`-escaped raw text twice, an 8.3 path could be rebuilt.

## 5. Stopped tests

None. lean_check_proof (17) and lean_search (2) fail for want of an isolation backend (blocked-escalated). That is known and excluded. Runs, snapshots and results were deleted.
