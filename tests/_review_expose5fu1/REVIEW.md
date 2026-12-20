# Review expose5fu1 (fu5 review 1): 3c44af7d..8d6a4805

Rerun: `python tests/_review_expose5fu1/run_snapshot.py REV --target tests/_review_expose5fu1/<file>` (one process per file, 300 s cap, 120 s per node, fresh homes and temps under runs/<n>).

## 1. Verdict

NOT READY. The floor design holds: corruption comes first at the read, save and export doors, floors stay in the process and never fall, and the wording and restart pins hold. Four findings remain. All four also fail at 3c44af7d, so none is a regression.
- EX5R1-1 breaks ruling 10 at the load door.
- EX5R1-2 bypasses the floor through an equivalent NTFS spelling.
- EX5R1-3 publishes a load whose reply is a refusal.
- EX5R1-4 is a limit candidate.

## 2. Findings

**EX5R1-1: a same-generation edit is not reported as corrupt by load_state.** Must-close (ruling 10).
- Node: `test_load_fork_first.py::test_edited_{active,export}_at_confirmed_generation[load_state-*]`, 8 rows.
- Setup: the record keeps its floor generation, but its bytes are edited and one ordinary field also breaks.
- Failure: `{'code': 'G6_E_ABSTRACTION_NOT_TIGHTENED', 'error': 'ValueError: invalid saved entry fields or lineage'}`. The same file is LIBRARY_CORRUPT at describe_domain and save_state (12 control rows pass).
- Cause: server.py:1302 `Library.load(source)` runs the field validation in `_from_state` (library.py:949-968, 980-1025) before the floor check at server.py:506.
- 3c44af7d: fails.

**EX5R1-2: the `::$DATA` spelling loads a rolled-back export.** Must-close (rulings 4 and 9, and R2-5), unless the lead rules such a spelling a limit.
- Node: `test_equivalent_spellings.py::test_stream_spelling_cannot_load_a_rolled_back_copy`, 4 rows.
- Setup: `load_state("bk/backup.json")` is refused, but `load_state("bk/backup.json::$DATA")` reads the same bytes.
- Failure with a state file: `'loaded': 'bk/backup.json::$DATA', live_records 40, active_disk_records 40`. The older copy is written into the active file. With no state file, see EX5R1-3.
- Cause: `_state_key` (library.py:241-271) keeps the stream suffix, so the floor lookup (library.py:307) and the join (library.py:454) both miss.
- 3c44af7d: fails.

**EX5R1-3: a refused load_state has already replaced the live library.** Must-close (ruling 2: a refusal loses no unsaved live work).
- Node: `test_load_refusal_keeps_live.py::test_lock_directory` and `::test_read_only_folder` (the test's own deny ACE, removed in finally).
- Setup: no state file is configured. The backup lies in a folder the person can read but not write.
- Failure: `generation (3, 4), live_records 40, reply NOT_TIGHTENED 'PermissionError…backup.json.lock'`. The unsaved 41st record is gone, and the reply says nothing was loaded.
- Cause: server.py:556-568 publishes, then the reply's `_state_lock` (server.py:340, library.py:68) raises an OSError. server.py:351 does not catch it, so it reaches `_err`.
- 3c44af7d: fails.

**EX5R1-4: an OS-error reply carries the absolute spelling that the floor map holds.** Limit candidate.
- Node: `test_reply_paths.py::test_os_error_reply_has_no_floor_spelling[save_state|load_state]`.
- Failure: `"PermissionError: … '<drive>:\\users\\…\\bk\\backup.json.lock'"`.
- Cause: server.py:765 copies `str(exc)`.
- 3c44af7d: fails. This is not floor data.

## 3. Answers

(a) Yes, except at the load door (EX5R1-1). `test_corrupt_first.py` passes 111 of 111. It covers 9 causes (missing, empty replaced folder, generation -1 or true, no library, fork, and each in a replaced folder) at 9 MCP doors. It also covers export-target damage, startup, and recovery from a backup. Every damaged record is also below its floor. At 3c44af7d, 14 rows fail (the EX4R3-1 family).

(b) Confirmed by `test_no_floor_on_disk.py`, which passes at both revisions. The sequence covers saves, exports, a junction-named export and load, refused rollbacks and forks, a recovery, a hard-link export and a restart. Every file written is then checked:
- the keys are exactly version, generation, library and domains, and library has the 3c44af7d keys;
- the bytes equal `json.dumps` of the record;
- every lock file is one NUL byte;
- no file or decoded reply holds a floor key or digest.

The only path leak found in replies is EX5R1-4.

(c) No floor fell, except through EX5R1-2. Case, dot and 8.3 spellings pass. So do retarget and return (invariant 4), a followed reload that raises every held spelling, and 25 concurrent mixed calls. The six raise sites are covered by the lane's per-door test and its AST inventory. A `\\?\` spelling is refused with PATH_REFUSED.

(d) Holds. The EX4R3 nodes (10 of 10), 605b1c6f (fu4_repair2 15 of 15), the hard-link nodes and the None-provenance lane nodes pass.

(e) Holds. `test_ordinary_not_superseded.py` passes: a save, a write and an export after an identical folder replacement, and an export over a newer folder. The lane's truly-superseded node passes. `_raise_floors` never touches `_publication`.

(f) Holds. `test_retire_wording.py` passes 3 of 3 for rollbacks through replaced folders: the receipt, the basename, restart and retire are named, with no local path, and a restart loads the copy. The r25 and fu3_repair3 pins pass.

(g) The lane tests corruption-first at MCP level only for a describe fork and an export fork. There is no load-door row, which is where EX5R1-1 lives. `test_each_receipt_raises_process_floor` asserts only that some receipt was issued. On Windows, no fixture skips.

(h) No regressions:
- all 25 lane files pass, including fu5_repair1 (30 of 30);
- reviews 4fu1, 4fu2, 4fu3, 3fu3, 3fu2 and 3fu1 pass (one xfail as before).

The six fu2_repair3 fault-matrix files need more than the 120 s node limit. With `--timeout=295` they pass in 253-270 s at head and 244-263 s at base, close to the 300 s cap.

## 4. Unreproduced suspicions

- Per-directory case sensitivity: normcase would join two distinct files.
- `_issue_receipts` "restore a current copy" lacks the restart wording. It looks reachable only in a race.
- If `_raise_floors` raises inside `_commit`'s finally (server.py:458), the reconciliation after it is skipped. No reachable conflict found.

## 5. Tests the sandbox stopped

None. The ACL fixture ran, and its deny ACE was removed and checked.
