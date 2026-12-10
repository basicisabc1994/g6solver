# Review expose3fu2 (fu3 review 2), range f8790867..f67ec73c

## 1. Verdict

**Not ready: three must-close product findings, one test-only must-close, one item for the lead to rule on.** EX3-1 is closed: review 1's three nodes pass at head, and the alias/race probes pass. The new export path breaks the true first run (autosave configured, no file yet), which also exposes an older read defect. All the lane's own tests pass.

To rerun: `python tests/_review_expose3fu2/run_snapshot.py REV [--target FILE]`. The runner now also puts the target's own folder on PYTHONPATH, so the prior review folders collect.

## 2. Findings

**EX3R2-1 [MUST-CLOSE, regression]: a first-run export refuses, writes anyway, and quarantines the session.** Nodes in test_first_run_export.py:
- `test_first_run_export_to_backup_is_a_normal_export`, :35: blocked, `FileNotFoundError ... state.json`.
- `test_first_run_export_refusal_writes_nothing`, :44: backup.json was written despite the refusal (breaks rule 2).
- `test_first_run_export_does_not_quarantine_the_session`, :51: `_disk_error` = "Saved evidence cannot be confirmed".
- `test_first_run_export_then_load_dataset_works`, :64: the next load_dataset is refused.

Cause:
- server.py:427 and :436-444: `_commit` reconciles from `authority`, the absent active file.
- library.py:342-352: three failed opens quarantine the library.
- The reply also fails at server.py:327/:336, where `saved_current(active)` opens the absent file (library.py:634).

At f8790867, nodes 1, 2 and 4 pass. Node 3 fails there only because of EX3R2-2.

**EX3R2-2 [MUST-CLOSE, pre-existing]: with autosave configured and no state file yet, every read is refused until the first write.** Node: `test_first_run_with_configured_autosave_lists_an_empty_library`, :29. The leaderboard is blocked-escalated with `FileNotFoundError`, which breaks rule 3 ("leaderboard ok and empty"). Cause: server.py:336 `view.saved_current(reply_path)` → library.py:632-635 opens a file that does not exist. It fails at f8790867 too. The lane's first-run node leaves ABSTRACTION_MCP_STATE unset, so it misses this.

**EX3R2-3 [MUST-CLOSE, rule 3]: "startup" is really "this facade holds no durable token", so in-session library-less records are served as empty and normal.** Nodes in test_rule3_boundary.py:
- `test_in_session_explicit_load_of_libraryless_file_is_corrupt`, :26: autosave off, an evaluated entry, then load_state. The reply is qualified-draft with `n_entries: 0`, and the session's entry is replaced by an empty library.
- `test_in_session_libraryless_active_file_after_empty_first_run_is_corrupt`, :44: a library-less active record appears in session and is adopted as an empty library.

Cause: library.py:233-235 (`self._saved_generations` as the startup test) and :668. The control `test_control_explicit_load_with_prior_save_is_corrupt` passes, so one unrelated earlier save flips the verdict. Both nodes fail at f8790867, but with a different error: `KeyError 'library'`, NOT_TIGHTENED.

**EX3R2-4 [MUST-CLOSE, test-only, lead note]: 6f9dd7c3 left `tests/_review_expose2fu1/fu3_support.py` reading the reply's own error text.** 3a815f53 then extended that helper's causes. Nodes in test_lead_note_helpers.py, both failing at head:
- :24: `blocked()` takes no `cause`.
- :28: `expected_code()` follows the reply's text, so a corrupt scenario answered NOT_TIGHTENED with generic text still passes.

At f8790867, :24 fails and :28 passes.

**EX3R2-5 [LIMIT, lead to rule]: an export's receipt blocks a later load of an older copy of the same target.** Node: test_export_then_restore.py::`test_export_receipt_does_not_block_loading_an_older_copy_of_the_target`, :57. The load is refused with "Saved library generation went backwards; restore the current state file", which names the wrong file. Cause: the export receipt (library.py:606-613, published at server.py:556-573) is then checked as a high-water mark at server.py:478 → library.py:236-238. It also fails at f8790867.

## 3. Answers

**(a)** Review 1's three EX3-1 nodes pass at head. Live state is never adopted from a target.

I raced an export against another writer: Library.save is patched so that another instance publishes a newer active generation just before the export's CAS. The newer record survived for 7 target spellings: plain, `./`, `sub/..`, upper case, absolute, trailing dot, and a junction (test_export_alias_race.py, 7/7 pass at both revisions). Every alias goes through `_inside_dir`, which calls realpath, so it reaches the CAS path.

Higher, equal, lower, corrupt and missing targets are covered by the lane's matrix (35 passed). No refusal lost unsaved work, except in the first-run case (EX3R2-1).

**(b)** Ruling 3 holds for a library-less file present at startup, and for one deleted after a confirmed save. It fails in two directions:
- A missing *file* at first run with autosave set (EX3R2-2, EX3R2-1).
- A library-less record in a session that has no token (EX3R2-3).

As the ruling allows, a library lost after a confirmed save and then a restart starts empty. The next autosave makes that empty library permanent.

**(c)** test_code_split_all_handlers.py: 34/34 pass at head. These are the three causes × the ten handlers the lane does not cover (evaluate, propose, refine, revalidate, lift, record_evaluation, load_dataset, self_debug, diagnose, save_state), each called twice. Every one gives LIBRARY_CORRUPT with its exact text and writes nothing. Ordinary failures (unknown entry, bad spec, unknown domain, corrupt-JSON export target) keep NOT_TIGHTENED. At f8790867 the ten missing-library nodes fail, as expected.

**(d)** The lane's fault matrix passes. These pass at head:
- export → newer work → load_state(backup), with autosave on and off;
- export → restart.

The restart node fails at base, which is EX3-1.

**(e)** f67ec73c's startup assertions match ruling 3 and still demand a full envelope. 3a815f53 passes the correct cause for step3's missing-library damage. 6f9dd7c3 is incomplete (EX3R2-4).

**(f)** Head results:
- repair2 35, 2c 15, 2c2 12, fu3_repair1 110, 1c 13, fu2_repair3 57, step3 79, fu_repair1-3 16/13/89, repair2/3 20/71, fu2_repair1/2 32/37.
- Prior reviews give the same results at head and base, apart from 3fu1's nodes, which pass at head.

These fail identically at both revisions:
- exposefu3's 7 known nodes;
- exposer1's known node;
- test_expose_inert.py: 12 failures, `'FastMCP' object has no attribute 'get_tools'` (environment);
- test_expose_inert_repair1.py::test_issuance_patch_applies_and_removes_retired_detector (CalledProcessError).

## 4. Unreproduced suspicions

- When an export refuses because its target is corrupt, the LIBRARY_CORRUPT message tells the user to "repair or restore the current state file", but the active file is fine. The message is misleading.
- The only way out of the EX3R2-1 quarantine appears to be load_state(backup). This was read, not run.
- The lock file as an export target (`state.json.lock`) was read only.

## 5. Tests the sandbox or harness stopped

The six `test_expose_inert_fu2_repair3_{exit,interrupt,runtime}_{single,second}.py` files hit the 120 s per-node pytest-timeout, inside hypothesis `run_gate`, at both revisions. That is a harness limit, not a verdict. None of my own nodes were stopped.
