# Review expose5fu2 (fu5 review 2): 99e67bd8..0455558e

Rerun: `python tests/_review_expose5fu2/run_snapshot.py REV [--target <file>]`. Each file runs in its own process (300 s cap, 120 s per node), with fresh homes and temps under runs/<n>.

## 1. Verdict

NOT READY. There are must-close findings: yes, two.

Repair 2 closes EX5R1-1..4 at every spelling that review 1 tested. It does not close them through a junction spelling. Such a spelling joins a held entry (design addendum: "a request that names a spelling always joins it"), but corruption is still classified only by the named key.

## 2. Findings

**EX5R2-1: a joined junction spelling skips corruption-first at the load door (EX5R1-1).** Must-close (EX5R1-1 ruling, ruling 10).
- Node: `test_alias_corrupt_first.py::test_junction_spelling_load_is_corrupt_first[junction-{active,export}-{bad_entry_status,bad_counter,version_2}]`, 6 rows.
- Setup: the record keeps its confirmed generation, but its bytes are edited and one field breaks. It is then loaded through `alias/` (a junction to the held folder).
- Failure: `{'code': 'G6_E_ABSTRACTION_NOT_TIGHTENED', 'error': 'ValueError: invalid saved entry fields or lineage'}` (and the counter and version variants).
- Controls that pass: the held spelling gives CORRUPT in all 8 rows. The junction with intact fields also gives CORRUPT, because the commit's `_refreshed_receipts` checks every alias.
- Cause: the new precheck at server.py:1352 runs `_check_saved_state(state, source)` for the requested key only. The junction key has no floor of its own, so `Library.load` at server.py:1361 validates fields first.
- 99e67bd8: fails. There the 6 held rows fail as well (EX5R1-1).

**EX5R2-2: a missing record with evidence is not "Saved library missing" through a junction spelling. An export there writes it.** Must-close (rulings 3 and 10, design invariant 6).
- Node: `test_alias_corrupt_first.py::test_junction_spelling_of_missing_record_is_corrupt[junction-active-load_state | junction-export-load_state | junction-export-save_state]`.
- Failure (load): `"FileNotFoundError: State file operation failed (errno 2): 'backup.json'"` with code NOT_TIGHTENED.
- Failure (save_state): `'saved': 'alias/backup.json'`. A record whose loss is known is silently recreated.
- Controls that pass: the held spelling is CORRUPT at both doors and writes nothing. A junction export into the active entry is CORRUPT too, because it is routed through the active write path.
- Cause: `_initial_absence` (library.py:308-314) checks evidence only for the named key and never for the spellings joined to its entry. It is reached from `_Operation(load_path=...)` at server.py:416 and from `save()` at library.py:839-840.
- 99e67bd8: fails (the same 3 rows).

## 3. Answers

**(a) Doors, spellings and masking:** closed except for EX5R2-1/2.
- Review 1's suite passes 160 of 160 at head: corrupt-first 111, load_fork_first 20, spellings, refusal-keeps-live and reply_paths.
- Unicode case pairs are not folded by NTFS, so they cannot bypass the floor (probe).
- Trailing dots and spaces are stripped by `abspath` before `_state_key` sees them, which gives the canonical key. This is harmless, but the new trailing-dot check is dead code.
- Stream, device and `\\?\` spellings are refused. A UNC spelling fails containment.
- `test_masked_os_errors.py` puts a directory at the active or export lock and checks 11 doors: describe, leaderboard, diagnose, record, evaluate, save and load (active and export), find_counterexamples and revalidate. No reply carries a local path. They also pass at 99e67bd8, so they do not separate the revisions there; the lane's masking node does.

**(b) Safety flag:** holds (`test_safety_flag.py`, 7 of 7).
- While the flag is set, save_state export, record_evaluation, evaluate_abstraction and leaderboard are all blocked.
- No file is written, live content is unchanged, `promotable()` returns [] and `promotable_kinds` is empty.
- The flag clears after each of three recoveries: a load from a backup, restoring the bytes and then a read, and restoring the bytes and then a load. It is carried by `snapshot()` and `fork()` and cleared in both after recovery.
- It is set only by a refused generation-0 record that is the active entry. It never replaces content.

**(c) Concurrency and deferred publication:** holds (`test_deferred_load_race.py`, 3 of 3; 2 of them fail at 99e67bd8).
- An in-process commit or another process's save inside the deferred window refuses the load. The racer's record survives: 42 records live, or the newer generation on disk.
- The deferred path writes nothing to disk, so a crash between the checks and the publication loses nothing.
- review 1's 25-way concurrency node passes.

**(d) Regressions:** none.
- Lane files pass: fu5_repair2 22/22, fu5_repair1 30/30, fu4_repair3 5/5, fu4_repair2 15/15, fu2_repair2 37/37 (lead-note hook), and fu2_repair3_step3 79/79 (the :283 pin).
- Prior reviews pass: _review_expose4fu3 10/10, _expose4fu2 10/10 and _expose3fu3 18/18 (r25 pins).

## 4. Unreproduced suspicions

- The deferred publication happens after `saved_current` releases the durable lock. A successor written in that gap leaves live one generation behind until the next door refreshes.
- A deferred load calls `_refreshed_receipts`, which issues the source spelling's receipts on live before the final check. A refused load therefore leaves new evidence, but not new content.
- Any publication swap during the deferred window refuses the load as superseded, even an unrelated `_observe_path`. A retry succeeds.
- The flag is set only for generation 0. A refused gen>=1 rollback of the active file is not flagged until the next MCP door quarantines it, so only a direct Python `promotable()` sees the gap.
- Repointing ABSTRACTION_MCP_STATE at a fresh path clears both the flag and the quarantine (`_initial_absence`, already present before this range).
- `_exception_text` passes `exc.filename` to `os.fsdecode`. An integer filename would raise inside the failure reply.
- Per-directory case sensitivity (review 1) is still untested.

## 5. Tests the sandbox stopped

None. Junctions were created with `_winapi.CreateJunction` and removed in `finally`.
