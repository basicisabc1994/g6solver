# wimpfu3 review 5 (8d5ac613; range da07ba74..8d5ac613)

To rerun: `python tests/_review_wimpfu3r5/run_review.py REV [test_r5_x.py | test_r4_x.py | test_r3_x.py | r2 | tests/...]`. The runner starts one pytest process per file, with a 300 s limit per process and 150 s per test, fresh homes and a snapshot-only PYTHONPATH.

Totals at head: splice 88/88, strict 89/89, depth 62/62, r4anchor 12/12, m2 30P 5F, guards 11P 5F.

## 1. Verdict

Must-close findings: YES (F1). There is one limit (F2).

## 2. Findings

**F1 (must-close; it becomes a limit only if the lead rules otherwise).** An install whose settings change landed is rolled back when the crash came before the `receipt` intent was written.
- Nodes:
  - `test_r5_m2.py::test_landed_install_hand_restored_with_another_save_is_final[ready-landed-{recover,doctor,remove,install}]`
  - `::test_landed_install_hand_restored_keeps_its_allowance[ready-landed]`
- Failure: "recovery could not finish (G6_E_STATUSLINE_CHANGED: allowance settings changed during rollback; inspect $G6_HOME/allowances/settings.json by hand…)". The second attempt refuses the same way, so the person is in a refusal loop. Without another writer's save, the install's own allowance save is rolled back (the allowance file is deleted).
- Cause: install writes the `ready` step before `os.replace`, and the `receipt` step only after it (setup.py:1419-1421). After a hand restore, recovery treats only `receipt` and `installed` as final (:1241). A `ready` journal becomes a rollback (:1248-1253), and `_statusline_restore_files` then refuses (:1083-1085).
- This contradicts docs/allowances.md:146-150: "completed once its owned settings change has landed … Only an interrupted installation whose owned settings change never landed is rolled back". The crash cut "settings written" in (d) is exactly this case.
- The two cases can be told apart. Create and fill the staging file under its own intent before `ready`; then a `ready` journal with no staging file means the change landed.
- da07ba74: FAIL. All of the receipt cuts fail there too.

**F2 (limit; also at base).** If the allowance file is invalid but not too deep, install sends the person to the wrong file.
- Node: `test_r5_guards.py::test_invalid_allowance_file_refusal_names_that_file[nan|array|truncated|invalid-utf8|comment]`.
- Failure: "nothing was installed (G6_E_STATUSLINE_CHANGED: settings changed since read … Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand.)"
- Cause: L1 covers only `_JsonNestingError` (setup.py:1373-1377). Other parse errors, and the "not a JSON object" refusal (:1379), go through `_statusline_failure`'s generic CHANGED text (:865).
- Nothing is changed. da07ba74: FAIL.

## 3. Answers

**(a) Splice.** Covered 14 layouts:
- compact; pretty with CRLF; BOM with tabs
- duplicate top-level statusLine pairs; a duplicate `command`
- keys spelled with escapes (`statusLine`, `command`)
- a decoy statusLine nested in another object, inside a string and in an array
- escapes, lone surrogates, raw U+2028 and é
- adjacent literals with an empty key; a `null` first duplicate
- leading and trailing whitespace; the owned key as the first member
- 0.8 MB string plus 40k numbers; a foreign value 1000 levels deep

The owned token is the only change at install (prefix and suffix of the template are byte-identical). Removal gives back the exact original. After a foreign edit, remove, recover and doctor (after a crashed remove) and install keep every foreign byte. Rollback after a landed change plus a concurrent foreign edit also keeps them. An owned command spelled with escapes round-trips. All 88 pass; base fails all 88 because it re-serialises. No splice wrote invalid JSON, and none changed or dropped a foreign token.

**(b) Strictness.** I injected NaN, ±Infinity, block and line comments, trailing commas in arrays and objects, single quotes, a leading zero, `+1`, `.5`, hex, invalid UTF-8, a control character, an unterminated string, a second BOM and trailing garbage. Each one, at all four doors after install and at install itself, is refused with a code and changes nothing in settings or G6_HOME. Duplicate foreign keys are still accepted and kept. The results match da07ba74, which differs only in byte layout.

All c22ac5ad guards are non-vacuous: none of the guarded tokens appears in the installed bytes before injection (10 nodes).

**(c) M1.** Probed owned and foreign depth at parser bound −40, −3, −2, −1, 0 and +1. Every depth install accepts stays manageable at doctor, recover, remove, reinstall and after a hand restore. Beyond the bound, install names the exact depth and later doors never say UNMANAGED or "not managed". A guard node confirms that both branches ran. No RecursionError escaped.

**(d) M2.** Crash children were cut at `allowances`, `ready` (not landed), `ready` (landed), `receipt` (no record) and `receipt` (record written).
- Without a hand edit, every cut ends whole at all four doors.
- Both `receipt` cuts, hand-restored with another writer's allowance save, retire all three evidence files at every door, twice. The other save and the install's own allowance save are kept.
- The `ready` (landed) cut fails: F1.

**(e) Regressions.** These pass at head: r3 (crashcuts 75, evidence 36, fence 31, json 16, wholestate 31), r4 n1 25/25, lane tests (fu3_repair1 50, fu3_repair2 24, fu3_splice 11, fu2_repair1 21, fu2_repair2 15, fu2_repair3 6, fu_repair3 39).

The GREEN claim "review 4 runners pass" does not hold as stated:
- `test_r4_depth.py` fails 9 nodes at head: `deep_mixed_foreign…[1000|limit-150 × remove|recover|doctor]` and `beyond_parser_bound…[remove|recover|doctor]`. Their injection `replace(b'"foreign": 1.0', …)` now matches nothing, which is the same stale anchoring c22ac5ad fixed elsewhere. `test_r5_r4anchor.py` re-anchors only the injection step, with a guard, and passes 12/12 at head, so production is fine.
- Review 2's `test_lead_note_detects_plain_float_round_trip[True-*]` fails 3 nodes at head. With splicing, the plain-`json.loads` mutant no longer changes the bytes that lead note checks, so the mutant has become equivalent there. This is lost test sensitivity, not a production defect.

docs/allowances.md matches behaviour except :146-150 (F1). KNOWN_LIMITS matches.

## 4. Unreproduced suspicions

- Journals that embed `receipt=saved` (migration, and the retirement of a receipt that has no journal) are one level deeper than settings. A legacy receipt exactly at the parser bound could write a journal nobody can read. No older version could produce such a receipt.
- At the exact boundary, the parser bound depends on the C stack at each call site, so install and a later door could differ by a level or two. Not observed at −3..0.
- The POSIX flock path was not run.

## 5. Tests the sandbox stopped

None.
