# wimpfu3 review 4 (5411279d; range 48fff09e..5411279d)

Rerun: `python tests/_review_wimpfu3r4/run_review.py REV [test_r4_x.py[::node] | test_r3_x.py | tests/...]`. This runs one pytest process per file with a 300 s limit and a 150 s limit per test, using fresh runs/<n>/ homes and a snapshot-only PYTHONPATH. Totals at head and at 48fff09e: depth 8F 19P and 27F 0P; n1 8F 17P and 21F 4P.

## 1. Verdict

Must-close findings: YES (M1, M2). There is one limit (L1).

## 2. Findings

M1, must-close (N2 and N1). An owned statusLine with a nested key about 500 or more levels deep installs, but then blocks every door.
- Nodes: test_r4_depth.py::test_deep_value_inside_owned_statusline_installs_and_never_blocks_later_doors[600-doctor|recover|remove|install] and ::test_completed_install_with_deep_owned_original_restored_by_hand_retires[600-doctor|remove|install] (7 nodes).
- Failure: "nothing was changed (G6_E_STATUSLINE_UNMANAGED: JSON nesting depth exceeds the supported bound; Edit statusLine in ...settings.json by hand.)". The parser bound here is about 2979. No depth number is given, and the refusal comes far below the parser bound.
- Cause: `_json_same` is still recursive (setup.py:485-491; two Python frames per level). It is reached through `_statusline_transaction` (:1069-1070), `_statusline_matches` (:806-807) and `_statusline_at_original` (:817). The install itself writes the value without trouble, because serialization is iterative.
- Effect: G6 installs, and then neither remove nor doctor nor recovery can take its own observer out. Hand restoration of the deep original (N1) refuses too. Doctor's fix (doctor.py:360, a non-CHANGED code) says to run --remove-statusline, which refuses the same way.
- 48fff09e: FAIL. Base also fails at depth 400; head passes 400.

M2, must-close (N1 boundary; docs mismatch). An install whose owned settings change landed, then died (journal `receipt`, or the receipt written with the journal still at `receipt`), is treated as a dead install.
- Nodes: test_r4_n1.py::test_landed_install_restored_by_hand_with_another_allowance_save_is_a_final_decision[journal:receipt|record x recover|doctor|remove|install] (8 nodes).
- Failure: "refusal loop: ... recovery could not finish (G6_E_STATUSLINE_CHANGED: allowance settings changed during rollback; inspect $G6_HOME/allowances/settings.json by hand before retrying.)". The second attempt refuses identically.
- Cause: setup.py:1129-1139. Only state `installed` counts as a final decision. Every other install state with rollback_files becomes `rollback`, and `_statusline_restore_files` then refuses (:971-973).
- Why this is wrong: recovery rolls this same journal forward (:1166-1179), so the change is committed in effect. docs/allowances.md:146 limits rollback to an installation "whose owned settings change never landed". After a crash, the person who follows "edit statusLine by hand" and has another allowance writer is stuck.
- If the lead rules that `receipt` counts as uncommitted, this becomes a limit and the docs sentence needs changing.
- 48fff09e: FAIL.

L1, limit. Beyond the parser bound in G6's allowance file, the refusal names the depth but sends the person to the wrong file.
- Node: test_r4_depth.py::test_allowance_file_beyond_parser_bound_names_that_file_not_the_statusline_step.
- Failure: "nesting depth 3180 exceeds the supported bound; Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand."
- Cause: setup.py:741-744 always gives the settings.json step. The raise comes from :1267.
- 48fff09e: FAIL (uncaught RecursionError).

## 3. Answers

(a) For the completed install, retirement is whole. Crashes after each retirement intent (remove_receipt, remove_backup, remove_journal), followed by another writer's allowance save and two retries through recover, doctor or remove, pass (9 nodes). Three concurrent recoveries end whole with the save kept. No mix was found and no allowance save was undone. The one exception is M2's landed but uncommitted journal.

(b) An extra key inside the statusLine refuses CHANGED with the receipt, backup and journal all kept (4 doors). The original with another layout and key order retires (3 doors). Number spelling follows the ruled canonical compare. For an install that never landed (prepared to ready), rollback is unchanged and was not retested. The wrong refusal is M2.

(c) Foreign values pass: mixed array/object, 1000 deep and parser-bound minus 150 deep, at all 4 doors. They carry bracket-bearing strings, escapes, -0.0e-0, 1E+400 and duplicate keys, and are kept token-verbatim in strict JSON. Beyond the bound, every door names the exact depth (checked against an independent scanner). The input stays byte-identical, without "settings changed since read". Deep values inside the owned value fail (M1).

(d) The hard-link completion: the repair test passes at head (see (e)). Masking held in every diagnostic I produced: no raw parser, base64 or OS text appeared. The inventory and backup notes named only existing files.

(e) I ran these at head through this harness:
- Review 3: crashcuts 75/75, evidence 36/36, fence 31/31, json 16/16, wholestate 31/31.
- Repair test tests/core/test_wire_improve_fu3_repair1.py: 50/50.
- Review 2 ('r2', run from the snapshot root): 92/92. Run from its archived path, it gives 15 failures; that is a harness artifact, because no isolation is applied there.

I did not rerun the other prior suites (wimprover1..4, wimpfua1..3, wimpfu2r1); the ops 67-file run covers them.

Docs:
- Line 146 contradicts M2.
- Lines 183-186 claim no recursion limit shallower than the parser's. That holds for traversal and serialization, but comparison breaks it (M1).

## 4. Unreproduced suspicions

- An older completed-install journal without before_data would read the backup after its retirement and could loop on IO. Not tested.
- A journal stopped at `ready` after the replacement landed probably behaves like M2. Not tested separately.
- Dead installs that never landed, with another allowance writer, still refuse until the person edits the allowance file. This is the ruled behaviour, but nothing a person can do resolves it.
- The POSIX flock path was not run.

## 5. Tests the sandbox stopped

None.
