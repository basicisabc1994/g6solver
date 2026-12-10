# Review expose4fu3 (fu4 review 3): 23862f29..605b1c6f

Rerun: `python tests/_review_expose4fu3/run_snapshot.py REV --target tests/_review_expose4fu3/<file>`. Each file runs in its own process with a 300 s cap, a 120 s limit per node, and fresh homes and temps.

## 1. Verdict

NOT READY. There are three must-close findings. Two of them (EX4R3-1 and EX4R3-2) are regressions that repair 3 introduced: every node passes at 23862f29. EX4R3-3 is EX4R2-2 coming back on a narrower path. The lane and prior suites stay green at 605b1c6f: fu4_repair3 5, fu4_repair2 15, fu4_repair1 12, _review_expose4fu2 2+4+2+2, and _review_expose4fu1 34+3+5+4+4+2.

## 2. Findings

**EX4R3-1: replacing a plain folder discards the receipt, so a rollback or a same-generation fork is served.**
- Nodes in `test_folder_replace.py`, each with `[True]`:
  - `test_active_rollback_through_a_replaced_folder_stays_refused`
  - `test_active_same_generation_fork_through_a_replaced_folder_is_corrupt`
  - `test_export_receipt_high_water_mark_survives_a_replaced_folder`
- Setup: the folder is renamed away and a new folder with the same name receives an older or diverged state file. This is what a restore from backup, a sync tool or a checkout does. No junction is involved.
- Failures:
  - Rollback node: `replies: [(40, 'qualified-draft', …), (40, …)], receipt: 1`. The generation 1 file is adopted after a generation 2 receipt.
  - Fork node: `(41, 'qualified-draft', …) x2, disk_error: None`. A different generation 2 is served, not blocked as corrupt.
  - Export node: `'loaded': 'bk/backup.json'`. The R2-5 high-water mark is gone.
- Controls: the `[False]` rows write the same bytes in place and stay refused.
- Cause: library.py:358-374 `_discard_retargeted_receipts`, called from `_initial_absence` (:281) and `_check_saved_state` (:294). It retires a receipt on ANY change of the parent's identity, so it cannot tell ruling 8's junction retarget from an ordinary folder replacement. That breaks ruling 6 (generation rises strictly; a same-generation change is corrupt) and R2-5.
- 23862f29: passes (all 6 rows). Must-close, unless the lead rules a folder replacement equal to a retarget.

**EX4R3-2: a junction spelling that was retired and then points back at the active folder can never be exported to.**
- Node: `test_retire_and_return.py::test_export_to_junction_spelling_pointing_back_at_the_active_entry[True]`
- Setup: the junction is retargeted away (the receipt is retired, `retired_before_export: True`), then pointed back at the active folder, which can be stat'ed.
- Failure: `SupersededEvidenceError: The export target may be the active entry; retry after its folder can be confirmed.` Retrying never helps. The `[False]` control, with no excursion, saves.
- Cause: library.py:406-409 adds the requested `names` to `held` and then subtracts the retired names. So `_entry_aliases(authority, path)` at server.py:587 drops the explicitly requested spelling, and its comment "Explicit use can bind it" does not hold. The export then reaches `save(export=True)`, where library.py:782 `_entry_relation(...) is not False` (True here) refuses it.
- This breaks the owner direction that functionality must stay accessible. Only a load_state through that spelling, or a restart, rebinds it.
- 23862f29: passes. Must-close.

**EX4R3-3: EX4R2-2 comes back when the junction's receipt was issued while its folder could not be stat'ed.**
- Node: `test_unstatable_receipt_retarget.py::test_retarget_after_receipt_issued_with_unstatable_folder[True]`
- Setup: the test's own deny ACEs: `(RA)` on sub/real and `(RD)` on sub. `os.stat(junction)` is asserted to raise.
- Failure: load_state("junction/state.json") records `junction_provenance: None`. After the ACLs are restored and the junction is retargeted to other/, load_state("other/state.json") gives `NOT_TIGHTENED … generation went backwards` (`junction_receipt: 2`). The `[False]` control passes.
- Cause: library.py:352 keeps `None` provenance, library.py:365 never retires a `None` provenance, and library.py:416-425 then joins the stale receipt into the new target. Ruling 8 says the receipt is "never imported".
- 23862f29: both rows fail, which is the original EX4R2-2. Must-close (a narrower form of EX4R2-2).

## 3. Answers

(a) Joins:
- False positive: only EX4R3-3, a receipt with `None` provenance.
- Over-discard: EX4R3-1. Repair 3 binds lineage to the parent folder's identity, which the design rejected for file id ("lineage follows the name").
- False negative: EX4R3-2.
- The join is still computed at use. The new `_receipt_entries` is provenance that is stored and compared later.

(b) Own saves and followed writes refresh every joined spelling, and lane and fu1 nodes pass. Concurrent writes are still refused by the CAS.

(c) Hard links: the fu1 and lane nodes pass. A same-name hard link in another folder has a different parent, so it is a plain export.

(d) EX4R2-1 now passes. Receipt versions are unioned under library._lock before the CAS and again before the swap. A true first run is not corrupt. An unstatable A does not block B (fu2 node passes).

(e) No hang. Every node finished well under its limit. The unknown-join refusals happen before any write.

(f) Lead note 605b1c6f matches ruling 8 as written. The unchanged spelling's receipt is compared exactly, and no fixture skips silently. The lane's repair3 unknown-parent node patches `os.stat` globally. That is acceptable, because the ACL node covers the real case.

(g) No regressions in prior review nodes or the lane's tests (see section 1).

## 4. Unreproduced suspicions

- `_entry_aliases`/`_discard` on a snapshot view: `saved_current` (library.py:870) can replace the view's publication, so a reply is superseded once and retried. Not shown to loop.
- In `_refreshed_receipts` (:431-441), a retarget between `_entry_aliases` and the loop's `_check_saved_state` could resurrect a retired token through the pre-copied `tokens`. This is a race and needs a hook.
- `aliases_active` (server.py:587) is still computed outside `_state_lock` (carried from review 2).
- Folders with unstable or zero `st_ino` (FAT, network shares) would retire receipts or join them wrongly. Not tested.

## 5. Tests the sandbox stopped

None. The ACL fixture ran, and its deny ACEs are removed and checked in finally.
