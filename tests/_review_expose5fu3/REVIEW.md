# Review 3 (expose-inert-fu5, 51b2c1d5..cf5adceb) - INCOMPLETE

Status: cut short by reviewer context limit. No test was written or run.

## 1. Verdict

No reproduced must-close finding (none tested). The verdict is not a pass: the review did not finish.

## 2. Findings

None reproduced.

## 3. Answers (a)-(e)

Not established by test. (a) Reading only: `_initial_absence` and `_check_saved_state` (src/g6/abstraction/library.py:299-341) now join through `_entry_aliases` (library.py:460-485). That join includes only spellings with a live `_receipt_entries` provenance.

## 4. Unreproduced suspicions (reading only)

- S1 (lead for EX5R2-2): `_initial_absence` (library.py:307-316) checks `_observed_state_paths` and `_receipt_floors` only for the aliases. Observed-only spellings (for example an unreadable record that was inspected but never got a receipt) are never joined, because they have no `_receipt_entries`. Floor-only spellings (receipts retired by `_discard_retargeted_receipts`, for example after the folder was replaced) are not joined either. Possible test: the held spelling has observed-only evidence; delete the file; load or save it through a junction. If the junction spelling then returns first-run, or save_state recreates the file, the ruling fails while the held spelling refuses.
- S2: `_issue_receipts` (library.py:356-366) raises SupersededEvidenceError when a floor is above the generation. Whether a corrupt record can surface as superseded there instead of LIBRARY_CORRUPT was not checked.
- S3 (pre-existing): `_state_digest` uses `allow_nan=False`, so NaN in the state raises ValueError.
- S4: the server's own doors (server.py:254, 416, 528-556, 616, 1352) pass keys that may already be normalised. Their alias handling was not checked.

## 5. Tests the sandbox stopped

None run. The harness was copied from tests/_review_expose5fu2 (run_snapshot.py, conftest.py, local_temps.py, support_fu2.py) and is ready for use.

## Review 3a (S1)

Verdict: MUST-CLOSE (observed-only evidence; EX5R2-2). Floor-only: LIMIT by design, not run.

Test: tests/_review_expose5fu3/test_r3a_s1.py (reviewer-written). An unreadable record at bk/backup.json is inspected by load_state through one spelling, so that spelling is observed and has no receipt. A junction alias -> bk is made with `mklink /J` (the sandbox allowed it). The record is deleted. The doors are then run through each spelling. Rows where observe == access are controls and pass (LIBRARY_CORRUPT, nothing written).

Failing nodes at cf5adceb (4 failed, 4 passed):
- `[held-junction-load_state]` and `[junction-held-load_state]`: `AssertionError: {'code': 'G6_E_ABSTRACTION_NOT_TIGHTENED', ..., 'error': "FileNotFoundError: State file operation failed (errno 2): 'backup.json'"}`. The record is treated as a first run, not as "Saved library missing".
- `[held-junction-save_state]` and `[junction-held-save_state]`: the reply is `saved: 'alias/backup.json'` or `'bk/backup.json'`, then `AssertionError: ('the missing record was recreated', ...)`. save_state writes the deleted record again.

Cause: library.py:306-316. `_initial_absence` counts `_observed_state_paths` and `_receipt_floors`, but only for `_entry_aliases(path)`. `_entry_aliases` (library.py:460-484) joins only spellings whose `_receipt_entries` value is live (library.py:470-472: "observation and a floor alone cannot import them"). An observed-only spelling of the same directory entry is therefore never consulted. The held spelling refuses while the junction spelling of the same entry takes the first-run path (server.py:416, load; library.py:842-843, save). That gives one entry two treatments, against the rule "one identity means one treatment". The docstring at library.py:303-305 itself counts an inspected unreadable record as evidence. Possible fix: for the absence check only, which refuses and never imports, also consult observed and floor spellings whose `_entry_relation(path, named)` is True.

Floor-only (a receipt retired after a folder replace or retarget) is not joined either. Design addendum line 66 and property 4 allow that, and after a folder replace the new entry never held a record, so it is a LIMIT, not a finding. It was not tested.

Head vs base: identical. 51b2c1d5 also gives 4 failed and 4 passed, with the same failing nodes and lines. The fault is not new in cf5adceb: base checked only the requested spelling, and repair 3 widened the check to live-receipt aliases, which still leaves the observed-only case open. It is within EX5R2-2's scope, though, and repair 3 does not close it.

## Review 3b (S2, S3, S4)

Scope: leads S2, S3, S4 (S1 is Review 3a). Base 51b2c1d5, head cf5adceb.

Review-2 harness (tests/_review_expose5fu2/run_snapshot.py HEAD, its own runner): 45 passed, 0 failed (test_alias_corrupt_first 24, test_deferred_load_race 3, test_masked_os_errors 11, test_safety_flag 7).

Runner: `python tests/_review_expose5fu3/run_snapshot.py REV --target tests/_review_expose5fu3/test_r3b_<lead>.py` (one file per process, 300 s cap, 120 s per node). Base runs used a temporary worktree of 51b2c1d5 (removed).

### S2 - corrupt record vs floor refusal: CLEAN

Test: test_r3b_s2.py (6 nodes). save_state writes bk/backup.json twice (floor = generation 2), then the record becomes corrupt: same generation with changed content, generation 1 without "library", or generation -1. load_state and save_state must answer LIBRARY_CORRUPT and leave the bytes alone.
Head cf5adceb: 6 passed. Base not run (no failure).
Reading: `_check_saved_state` (library.py:325-336) classifies invalid generation, missing "library" and same-generation digest changes before the floor check at library.py:337-342. `_issue_receipts` (library.py:358-360) is always preceded by `_check_saved_state` on the same or a larger alias set (library.py:490-494, 901-917, 1000-1002; server.py:528-536, 556-565). Residual (not run): a record below the floor that is malformed only in ordinary fields (for example "entries" not a list) answers "generation went backwards" rather than its field error, because `_check_saved_state` runs before `_from_state` in save/refresh/saved_current (library.py:530-534, 861-864, 945-946). Both replies are NOT_TIGHTENED; no code changes.

### S3 - NaN in a same-generation record: MUST-CLOSE (pre-existing)

Test: test_r3b_s3.py. After save_state (floor = generation 1), a field "review_extra" is added to the record's library at the same generation: NaN, or 0.25 as the control.
Failing nodes at cf5adceb (2 failed, 2 passed; finite controls pass):
- `[nan-load_state]`, `[nan-save_state]`: `AssertionError: {'code': 'G6_E_ABSTRACTION_NOT_TIGHTENED', 'state': 'blocked-escalated', 'error': 'ValueError: Out of range float values are not JSON compliant: nan', ...}`
Cause: library.py:333 calls `_state_digest` (library.py:295-297, `json.dumps(..., allow_nan=False)`) inside the same-generation check. The decoder accepts the NaN literal, and the digest raises a plain ValueError before SavedLibraryCorruptError can be raised, so `_failure_reply` (server.py:785-791) gives the ordinary code. Traceback confirmed directly: library.py:333 `_check_saved_state` -> library.py:296 `_state_digest`.
Base 51b2c1d5: the same 2 nodes fail the same way (pre-existing).
Effect: the door is blocked and the record is not rewritten (the byte check passes), but the correction says a same-generation content change is corruption and is never downgraded to a refusal. If the lead treats pre-existing classification-only gaps as out of scope, this is a LIMIT.

### S4 - server doors with other spellings of the held entry: CLEAN

Test: test_r3b_s4.py (16 nodes). save_state writes longfolder_review/backup.json. The record is then changed at the same generation, or deleted. load_state and save_state run through the case spelling, backslashes, dot segments, and the 8.3 short name of the parent folder. The volume made a short name, so no row was skipped.
Head cf5adceb: 16 passed (LIBRARY_CORRUPT everywhere, never rewritten or recreated). Base not run (no failure).
Reading: `_state_key` (library.py:251-293) is idempotent on an already-normalised key, so the doors that pass keys (server.py:254, 416, 616) get the same aliases. Not covered: a short final component after the file is deleted, if that spelling was never used while the file existed. `_state_key` cannot expand it (library.py:253-256 says so), and it does not join by basename (library.py:477). This is a LIMIT by design: the short spelling then names a different, new file, and the held entry is not recreated. Junction spellings are Review 3a's.

### Review 3b verdict

One must-close (S3), which is pre-existing and fails at base too. S2 and S4 are clean. Review-2 harness at head: 45/45 passed.
