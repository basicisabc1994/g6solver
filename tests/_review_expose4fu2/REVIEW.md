# Review expose4fu2 (fu4 review 2): 68bda4a7..2ef09832

Rerun: `python tests/_review_expose4fu2/run_snapshot.py REV --target tests/_review_expose4fu2/<file>` (each file in its own process, 300 s cap, 120 s per node, fresh homes and temps).

## 1. Verdict

NOT READY. Three must-close findings. Two of them also fail on 68bda4a7. EX4R2-3 is the review-1 finding EX4R1-2 coming back when the active file's folder cannot be stat'ed. The prior review suites and the lane's tests stay green at 2ef09832: tests/_review_expose4fu1 has 6 files (34+3+5+4+4+2 passed), test_expose_inert_fu4_repair2 15 passed, fu4_repair1 12 passed, fu2_repair2 37 passed.

## 2. Findings

**EX4R2-1: a refused door's receipt is lost when an earlier-started call commits.**
- Node: `test_receipt_race.py::test_refused_same_generation_receipt_survives_earlier_candidate`
- Setup: load_state(x.json) sees a same-generation change and is refused LIBRARY_CORRUPT, after recording x's first-decoded receipt. A revalidate that started earlier then commits.
- Failure: `{'receipt_after_commit': {'digest': None, 'generation': None}, 'receipt_before': 'b54b…', 'reply_loaded': 'x.json'}`. The same changed record now loads, and it is restored into the active file. The control (no concurrent commit) passes.
- Cause: server.py:505-509 writes the receipt into the live publication without a revision bump. Repair 2 unions only `_observed_state_paths` (server.py:575, :616, :628) before the swap at :617, so the stale candidate's `_saved_generations`/`_saved_digests` overwrite it. Ruling 3 counts "a saved generation or digest" as evidence.
- 68bda4a7: fails. Must-close (EX4R1-5's root, receipt half).

**EX4R2-2: a junction retargeted INTO another held entry imports a foreign receipt, which blocks or corrupts that entry.**
- Nodes: `test_retarget_into_entry.py::test_load_other_entry_by_its_own_name_after_junction_retarget[True]` and `::test_active_other_entry_follows_a_legitimate_writer_after_junction_retarget[True]`
- Setup: junction/state.json holds real's lineage (generation 2). other/state.json was exported at generation 1. The junction is then retargeted to other/.
- Failure 1: load_state("other/state.json") gives `NOT_TIGHTENED … generation went backwards`.
- Failure 2: with other/state.json active, a normal writer moves it 1→2, and the server answers `G6_E_LIBRARY_CORRUPT … content changed without a new generation`. `_disk_error` quarantines every door.
- Controls (junction removed instead of retargeted) pass.
- Cause: library.py:341-344. `_refreshed_receipts` joins at use (library.py:316-333) and then `_check_saved_state`s the new target's record against the junction spelling's receipt from the old file. The design's own risk test says "the new target unaffected", and ruling 3 is per path.
- 68bda4a7: the load node fails (CORRUPT); the writer node passes there.
- Must-close, unless the lead rules evidence merging on a retarget a limit.

**EX4R2-3: when the active folder cannot be stat'ed, an export through its junction spelling writes the active file and is then refused.**
- Node: `test_unknown_parent_export.py::test_export_to_junction_spelling_of_active_file_with_unstatable_folder[True]`
- Setup: list is denied on sub/ and read-attributes on sub/real/. os.stat(sub/real) fails with WinError 5, but the file stays usable by its full path.
- Failure: `{'refused export wrote the active file': {'active_generation': 2, 'message': "The reply's publication was superseded…", 'saved': None}}`. The [False] row passes.
- Cause: library.py:320-323 returns `{path}` (unknown), so server.py:579 `aliases_active` is False. The export then saves through the junction spelling (server.py:599, generation 2 on the active file, active receipt not updated). The reply's `saved_current(reply_path)` at server.py:341 then sees generation 2 ≠ receipt 1, and server.py:349 would also re-lock the same .lock file. Unknown must fail closed before any write. Ruling 2: a refusal writes nothing.
- 68bda4a7: fails both rows (EX4R1-2). Must-close.

## 3. Answers

(a) Join false positives: the only one reproduced is EX4R2-2, a retarget that makes two lineages one entry. For false negatives, junctions in the middle, case and trailing dot/space join correctly, because `abspath` normalises them. An unstatable parent makes the join "unknown", which is the root of EX4R2-3. The join is computed at use and never stored, but in `_commit_locked` (server.py:579) it is computed outside `_state_lock`.

(b) After an own save and after a followed write, every joined spelling carries one generation and digest, and the lane and review-1 nodes pass. A concurrent write through another spelling is still refused by the CAS.

(c) Hard links: the active bytes and receipts stay unchanged. backup.json gets only its own export receipt, including after a followed writer. These lane and review-1 nodes pass.

(d) A held A that really cannot be stat'ed, and is not just unreadable, does not block B: `test_unstatable_held_parent.py` passes 2/2 on both revisions. A true first run is not corrupt. EX4R1-5 observations survive, but receipts do not (EX4R2-1).

(e) No hang and no lock inversion: locks are non-blocking. The joined-spelling lock skip works. When the join is unknown (EX4R2-3), the export reply's second `saved_current` would lock the same .lock file again.

(f) Lead note 09de734b: its deny-parent rows leave the folder stat-able (probe: os.stat succeeds under (RD,RA,REA)), so the `_entry_aliases` OSError branch is no longer covered by the lane. `test_unstatable_held_parent.py` covers it and passes. The other notes (b6d3371d hard-link receipt, 2ef09832 fault string) match their rulings, and no fixture skips silently.

(g) No regressions (see section 1).

## 4. Unreproduced suspicions

- A junction retargeted between server.py:579 (the join) and save's locked write could send a requested export to the active file. Not tested; it needs a hook.
- save_state("state.json.lock") would os.replace the active sibling lock file, so other servers could lock a different inode. This predates the range and is untested.
- `_state_key` reuses a cached 8.3 expansion when the short name now names a different, re-created folder (the file is absent). This predates the range; the 8.3 status of the volume could not be queried.
- An os.stat fallback to (st_dev=0, st_ino=0) could join two unrelated folders. Not reached: stat raised WinError 5 instead.

## 5. Tests the sandbox stopped

None. Every node ran, including the test-owned ACL and junction fixtures. Deny ACEs are removed in finally, and their absence is asserted there.
