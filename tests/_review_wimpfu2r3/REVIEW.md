# wimpfu2 review 3 (70857755; range 02eca85f..70857755)

Rerun: `python tests/_review_wimpfu2r3/run_review.py REV [test_r3_x.py[::node]]` (one pytest process per file, 300 s, fresh runs/<n>/ homes, PYTHONPATH = snapshot only). Totals, head / 02eca85f: crashcuts 9F 66P / 57F 18P; evidence 24F 12P / 28F 8P; fence 31P / 31F; json 10F 6P / 7F 9P; wholestate 5F 26P / 24F 7P.

## 1. Verdict

Must-close findings: YES. Two are regressions introduced by repair 3 (N1, N2). Two show F7 and F8 closed only at the doors review 2 tested (N3, N4).

## 2. Findings

N1, must-close (regression). A completed install is rolled back as if it had died.
- Nodes: test_r3_wholestate.py::test_completed_install_restored_by_hand_is_not_rolled_back_into_a_stuck_mix[recover|doctor|remove|install] and ::test_completed_install_restored_by_hand_stuck_state_is_a_mix.
- Failure: "recovery could not finish (G6_E_STATUSLINE_CHANGED: allowance settings changed during rollback ...) ... the observer may still be installed".
- Cause: setup.py:1041-1048 tests only `operation == "install"` and the presence of rollback_files, never the journal state, and an install keeps its journal at `installed`. Then `_statusline_clean` (:822-837) deletes the receipt and backup before `_statusline_restore_files` refuses (:886-888).
- Scenario: install; another writer saves the allowance file; the person restores the original statusLine by hand (G6's own CHANGED step). Every door now refuses forever and leaves a mix: receipt and backup gone, journal kept. With no other writer, recovery silently reverts the allowance and the generation epoch, contrary to the docs' scope ("owned settings change never landed").
- 02eca85f: PASS.

N2, must-close (regression). A foreign value nested about 340 or more levels deep crashes every door.
- Nodes: test_r3_json.py::test_deeply_nested_foreign_value_does_not_block_owned_operation[400|600-install|remove|recover|doctor].
- Failure: "an uncaught RecursionError escaped the ... door".
- Cause: the recursive `retain` at setup.py:356-363. RecursionError is not caught at :1106, :1232 or :1283, so the user gets a traceback with no code. This breaks claim B.
- 02eca85f: PASS (depth 900 works).

N3, must-close (F8 not closed). Other unknown or corrupt evidence refuses uncoded, without the manual step.
- Node: test_r3_evidence.py::test_unknown_evidence_variants_keep_changed_code_and_manual_step: journal-not-json, journal-bad-rollback-files, journal-bad-before-digest, journal-bad-staging, journal-bad-allowances-after and receipt-not-json, each at 4 doors (24).
- Failure: "nothing was changed (Unterminated string ...)", "(the status-line rollback snapshots are invalid)", "(Only base64 data is allowed)". Doctor advises --remove-statusline, which also refuses.
- Cause: raw ValueErrors at setup.py:479/547, :867/:872, :530, :945 and :523.
- 02eca85f: FAIL.

N4, must-close (F7 and claim E at the recovery doors). An incomplete rollback run by recovery discloses no inventory.
- Nodes: test_r3_crashcuts.py::test_incomplete_recovery_rollback_discloses_inventory[dead-install|interrupted-rollback x recover|doctor|remove|install], and ::test_recovery_failure_names_only_an_existing_backup.
- Failure: "inventory omits the unrestored allowance". The text also names a "Backup:" file that the same recovery had already deleted.
- Cause: setup.py:1106-1113 and :1283-1287 never call `_statusline_rollback_note`; the backup note at :692-703 names a retired file.
- 02eca85f: FAIL. Interrupted-rollback fails at the same assertion; dead-install fails earlier (F1).

N5, limit (regression, rare input). Rolling back an install whose settings had a duplicate top-level statusLine is not byte-exact.
- Node: test_r3_json.py::test_in_process_rollback_with_duplicate_statusline_is_byte_exact.
- Failure: the settings are relaid out and lose the first duplicate.
- Cause: at setup.py:1059, `before` keeps both pairs but `restored` keeps one.
- 02eca85f: PASS.

N6, limit. An owned command containing a lone surrogate refuses with raw codec text and no G6_E code.
- Node: test_r3_json.py::test_owned_command_with_lone_surrogate_refuses_with_a_statusline_code.
- Cause: setup.py:1177 (statusline.py:104), with the message built at :1232-1234.
- 02eca85f: FAIL.

## 3. Answers

(a) F1 is closed at every install crash cut: 66/66 nodes pass (11 cuts, prior or fresh state, through recover, doctor and remove; 48 fail at the base). 24 nodes with one or two crashes inside the new recovery rollback end byte-exact pre-install, and a concurrent lock holder gives BUSY with no change. The F2, F3, F5 and F6 controls pass; F4 also passes at the recover, doctor and remove doors. Open: F7 outside setup (N4) and F8 variants (N3).

(b) Roll-forward contents match an uninterrupted install: receipt, allowance equal to allowances_after, generation, backup, and no staging. The mixes found are N1 and, for byte exactness, N5.

(c) Preview receives plain str values. The written files parse as strict JSON with foreign tokens verbatim. copy, deepcopy and pickle protocols 0 and 5 keep duplicate pairs. No public API returned a str subclass. The new crash is N2.

(d) 27 nodes pass: identity replaced, unreadable, or a real directory rename after the rollback intent, the backup retirement or the allowance restore. Each gives DIRECTORY_CHANGED with "G6 stopped writing", no later write and no .lock left behind, and a later recovery resumes to pre-install.

(e) N1 gives CHANGED guidance to edit settings that are already original. N3 messages are uncoded. N4 names a deleted backup. The docs' inventory sentence and their "interrupted installation" scope do not match behaviour.

(f) The restated nodes compare a byte-identical home, so they are no weaker than the ruling. The roll-forward node checks names and journal state only; my matrix covers the contents. Neither the note nor the repair covers a committed journal restored by hand (N1).

(g) Head, through this harness: review 2 92/92, repair1c 16/16, repair1c2 12/12, core repair2 15/15, core repair3 6/6 (after fixing a fixture clash in my harness).

## 4. Unreproduced suspicions

- Reverting a completed install's generation epoch (the N1 path) could reopen the old-builder ABA window. `_read`'s identity check guards it, and I did not reproduce it.
- Older install journals without rollback_files would retire without restoring. Not tested.
- The POSIX flock path was not run (Windows only).

## 5. Tests the sandbox stopped

None (no WinError 5 or ACL failures; the real renames ran).
