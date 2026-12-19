# fu3 review 6 of claude/050-wire-improve-fu3 at 9f7afa47

Range 8d5ac613..9f7afa47. Rerun: `python tests/_review_wimpfu3r6/run_review.py REV test_r6_ready.py test_r6_allowance.py`
(one pytest process per file, 300 s per file and 150 s per test, fresh homes under runs/).

## 1. Verdict

Must-close: YES (F1). F2 is a limit candidate. F3 is a residual gap in the earlier finding.

## 2. Findings

**F1 (must-close). After `ready`, a failed replacement deletes the staging file before rollback intent is saved, so later recovery treats the install as landed.**
- Nodes: `test_r6_ready.py::test_replace_failure_with_failed_rollback_intent_is_rolled_back_later[recover|doctor|remove]` and `::test_replace_failure_then_crash_before_rollback_intent_is_rolled_back_later[recover|doctor|remove]`.
- Failure line: test_r6_ready.py:81, `AssertionError: a never-landed install kept its allowance save: b'{\n  "profiles": {\n    "other": "keep",\n    "claude": "claude"\n  }\n}\n'`.
- Steps: os.replace on settings.json raises PermissionError after `ready` is written. Then either the rollback-intent write also fails (the same lock persists) or the process dies before saving it. Settings never change. Recovery retires the receipt, backup and journal, prints "already removed", and keeps the install's allowance save. The result is a half state that rollback was meant to prevent.
- Cause: setup.py:338 sets `cleanup = True` for every Exception, so setup.py:343 unlinks the journal-named staging file before the error path at setup.py:1449 persists `rollback`. setup.py:1253-1255 then reads `ready` with no staging file as "replacement consumed it". The commit's rule "ordinary caught write failures still clean up their staging file" is the defect. Journal-named staging should be kept until rollback intent is durable; recovery and clean already unlink it.
- At 8d5ac613: all 6 pass (rolled back).

**F2 (limit candidate). Staging deleted externally (antivirus or the person) while the journal is `ready` and settings never changed.**
- Node: `test_r6_ready.py::test_staging_deleted_externally_after_ready_is_rolled_back[recover|doctor|remove]`.
- Failure line: test_r6_ready.py:81 (same message).
- Cause: the inference at setup.py:1253-1255 cannot tell "consumed by replace" from "deleted by someone else". Nothing else is recorded, so this is inherent unless a further discriminator is added.
- At 8d5ac613: passes.

**F3 (limit; also at base). Invalid profile values in the allowance file are still blamed on settings.json at install.**
- Node: `test_r6_allowance.py::test_invalid_allowance_form_refusal_names_the_allowance_file[profile-number|profile-object|profile-list|profile-bad-token|profile-too-long]`.
- Failure line: test_r6_allowance.py:28. The message is "G6_E_STATUSLINE_CHANGED: settings changed since read or statusLine no longer matches G6's receipt; ... Edit statusLine in $CLAUDE_CONFIG_DIR/settings.json by hand."
- Cause: setup.py:1398 takes `profiles.claude` without checking it. `preview` calls profile_token, which raises a ValueError (allowance.py:48-50). `_statusline_failure` (setup.py:877) maps that ValueError to the settings.json step. The allowance reader itself refuses these values.
- At 8d5ac613: fails too.

## 3. Answers

(1) A plain os.replace failure after `ready` is handled correctly. The install's own error path saves `rollback` before recovery, and all four doors end whole with the prior allowance restored (`test_replace_failure_alone_*` passes at head). If that rollback intent cannot be saved or is interrupted, the half state follows (F1). The install door cannot show the difference, because a new install saves the same profile again.

(2) Recovery classifies it as landed and keeps the never-landed allowance save at recover, doctor and remove (F2).

(3) Results at each cut, at all four doors:
- **Staging filled, before `ready`.** Plain, hand restore and another writer's settings save all roll back whole with staging removed. With another writer's allowance save, that save is never undone.
- **After `ready`, before replace (staging intact).** Rolls back (review 5 and lead nodes pass).
- **After replace, before `receipt`.** Plain, hand restore, another writer's settings save, and restore plus allowance save are all final, keep allowances and leave no evidence. Results: 39/48 pass at head. The 9 failures are F1 and F2. At 8d5ac613 the stage-filled cut does not exist (its precondition fails), and the landed hand-restore nodes fail there (review 5's F1).

(4) Yes, review 5's F1 is closed. The committed tests/_review_wimpfu3r5 files are byte-identical (ignoring CR) to the reviewer worktree originals. No commit in the range edits them after 900c43e2. test_r5_m2 passes 35/35 at head and test_r5_guards 16/16.
- The lead note's re-anchors are real: both stale injections in test_r4_depth now use a layout-free regex plus `assert nested in target.read_bytes()`. The install branch seeds compact ORIGINAL, where `.replace` matches. test_r4_depth passes 27/27.
- The review 2 float mutant is real: it JSON-round-trips the restored bytes, which turns 1e9999999 into Infinity, and the lead note's `b"1e9999999" in after` catches that. Review 2 passes 92/92. The lead's repair3 file passes 16/16.
- I did not re-run the lead's depth mutants.

(5) Not every invalid form is covered (F3).
- Covered: NaN, Infinity, truncated, empty, whitespace, trailing comma, comment, invalid UTF-8, array, non-object profiles, and depth all name the allowance file (they pass at head; empty, whitespace, Infinity and trailing comma failed at base).
- No regression at the other doors: recover, doctor and remove with a later invalid allowance file stay ok and never mention it.

## 4. Unreproduced suspicions

- Install accepts allowance files that the allowance reader refuses without raising: unknown provider keys such as `profiles.other`, which the lead's own test also uses; files over 64 KiB; invalid `policy`. Install rewrites such a file without naming it.
- Duplicate keys in the allowance file are accepted, but the allowance decoder also accepts them (last wins), so this is not a finding.

## 5. Stopped tests

None. The sandbox stopped no test; all runs were outside it with fresh homes.
