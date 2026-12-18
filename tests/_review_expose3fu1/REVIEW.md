# Review expose3fu1 (fu3 review 1), range 4236ba10..f8790867

## 1. Verdict

**Defect found: one new must-close finding (EX3-1), with 3 failing nodes.** It is also present at 4236ba10, but it breaks a stated claim: fu2's "disk is the single authority" and fu3's claim 2 "live and disk never split". The seven fu3 claims hold under my controls and under the lane's own tests: test_expose_inert_fu3_repair1.py passed 110 and repair1c passed 13 at f8790867.

To reproduce: `python tests/_review_expose3fu1/run_snapshot.py REV [--target FILE]`. The runner git-archives REV into a snapshot under this folder and runs one file per process with a 300 s limit. It gives every run fresh homes and temp folders under runs/<n>/ and a per-node timeout of 120 s. Logs (result_*.txt) have local paths scrubbed.

## 2. Findings

### EX3-1 [P1, MUST-CLOSE]: save_state over an existing file adopts that file as the live library

The failing nodes are all in tests/_review_expose3fu1/test_export_adopts.py:

- `test_autosave_export_over_older_backup_keeps_disk_authority`
  - Fails at :32: `exported 40 == 41`.
- `test_autosave_export_over_older_backup_cannot_erase_active_records`
  - Fails at :52: record {x: 0.31} is missing from the active file.
- `test_no_autosave_export_over_existing_file_keeps_unsaved_work`
  - Fails at :79: `after 40 == 41`, with first error "SupersededEvidenceError: Saved evidence was reloaded before publication".

All three fail identically at 4236ba10.

Every step goes through MCP; there is no direct Python append:

1. With autosave on, save_state("backup.json") writes 40 records.
2. record_evaluation brings the active file to 41 records.
3. A restart autoloads 41 records.
4. save_state("backup.json"), whose generation this facade does not know, replaces the live publication with the backup's 40 records. The reply is blocked with "retry".
5. On retry, the save reports success (qualified-draft) but exports the stale 40 records.
6. The next record_evaluation CAS succeeds (the active token is unchanged) and writes 40 + 1 records. The active file's 41st record is silently lost.

With autosave off, exporting over a file left by an earlier session throws away the session's unsaved work: its evaluated entry and its appended record.

Cause:
- server.py:455: `_commit_locked` calls `library.refresh_from_disk(path)` with path set to the save_state target.
- library.py:276-292: `_refresh_from_disk` installs an unknown or newer record from any path as the whole live publication, and keeps the active path's token.
- library.py:276-277: the later refresh of the active file returns False at the equal generation, so the split lasts until some reply's reconcile heals it. Writes in between commit the stale view.

The export target should be CAS-checked (refuse, or overwrite at a new generation). It must never be adopted as the live state.

## 3. Answers (a)-(f)

**(a)** No reproduced case of cached or unverified evidence being served as established.
- `_evaluate` skips loaded_unverified (library.py:427).
- `_committed_reply` blocks loaded entries (server.py:591).
- promotable and advise_pruning exclude loaded entries.
- `_loaded_from_disk` keeps the reload warning on domain-only reloads.

**(b)** The repair tests pass, including the lock-fault matrix and restore at current + 1 (test_7, test_8). EX3-1 is the remaining live/disk split. The other path-adoption route is a restore race (server.py:486, `refresh_from_disk(source)`); it was only read, not reproduced (see 4).

**(c)** The lane tests for counter, trace_len and status damage pass, as do my startup controls. No write over corrupt state was reproduced.

**(d)** `_tool()` wraps every handler. test_4's equality with `_tool_manager._tools` would fail when a new tool is added. The split between LIBRARY_CORRUPT and NOT_TIGHTENED was correct in every repair1c case.

**(e)** Two lead notes are weaker than their rulings:
- 117998fc: `expected_code()` derives the expected code from the reply's own error text. It never asserts that a corrupt scenario carries LIBRARY_CORRUPT, so a corrupt state answered with a different error text and NOT_TIGHTENED would pass.
- b08c9d6f: dropped the full `blocked()` checks and the `_disk_error` check from test_present_invalid_generation. repair1c's `corrupt()` helper covers the same envelope, so nothing is lost in practice.

fa32b688 keeps every assert and reaches its generation through the product. This is acceptable.

**(f)** At f8790867:
- test_expose_inert_fu3_repair1.py: 110 passed.
- repair1c: 13 passed.
- test_nonfinite.py (my control for non-finite objectives): 3 passed at both revisions, so it is not a finding.

I did not get a result for _review_expose2fu4/test_fu2r4.py under this runner: it errored at collection because its own helper folder is not on this runner's PYTHONPATH. That is a harness limit, not a product failure. The lead's GREEN at f8790867 covers it.

## 4. Unreproduced suspicions

- With autosave off, a corrupt export target quarantines the whole in-memory library through `reconcile_from_disk(path)`. Later reads and save_state elsewhere are then refused with NOT_TIGHTENED ("Saved evidence cannot be confirmed"), so unsaved work cannot be exported.
- When the active file is unreadable, `save(restore=True)` writes its token + 1. On a fresh facade that is generation 1, which can reuse a generation another process already used. This fails closed.
- Some ordinary failures return a bare `{"error"}` or a partial reply with no warning_card, request_id or run_id:
  - lift_abstraction when the mechanism is domain-specific;
  - load_dataset on NaN data;
  - `_refused` for files that are not allowed.
  These are pre-existing and, read literally, outside claim 4 (which covers exceptions).
- Restore-source race at server.py:486: when no autosave path is set, a newer source is adopted even though the reply is a failure.

## 5. Tests the sandbox stopped

None. Every node of mine ran to completion at both revisions.
