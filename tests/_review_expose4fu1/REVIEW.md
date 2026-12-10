# Review expose4fu1 r1: claude/050-expose-inert-fu4, 1d2c6455..271d8fc8

Rerun: `python tests/_review_expose4fu1/run_snapshot.py REV --target tests/_review_expose4fu1/<file>` (Python 3.12, fresh homes and temps for each run, 300 s per file, pytest-timeout 120 s per node). Snapshots were deleted after the runs. The scrubbed logs are `result_*.txt`.

## 1. Verdict

NOT GREEN. There are 5 must-close findings. Four of them are new in this range (they pass at 1d2c6455) and one was already there before it. Directory refusal, the spelling keys and the prior nodes I reran all hold.

## 2. Findings

**EX4R1-1: the server's own save splits one file's lineage across its held spellings** (ruling 4)
- Nodes: `test_lineage.py::test_own_autosave_keeps_every_held_spelling_in_one_lineage` fails with `assert len(set(generations.values())) == 1`. The real path is at generation 2 and the junction is still at 1.
- `::test_selecting_held_spelling_after_own_save_is_no_false_reload`: after switching the state path to the held junction spelling, the next `record_evaluation` is refused with `SupersededEvidenceError: Saved evidence was reloaded; retry...`. That is a false conflict: nobody else wrote.
- Cause: save() records receipts only under the key it wrote (`library.py:700-711`). The alias copy at `server.py:586-590` runs for exports only, and reconcile skips refreshing when the generation is unchanged (`library.py:415`).
- 1d2c6455 passes. The control node passes at both revisions.

**EX4R1-2: on a true first run, an export through a junction spelling of the active file writes the file and is then refused**
- Node: `test_lineage.py::test_first_run_export_through_a_spelling_of_the_active_file_then_own_write[junction/state.json]` fails with `assert None == 'junction/state.json'`. The message is "The reply's publication was superseded". The active file was written at generation 1, so a refusal wrote something (ruling 2).
- Cause: `server.py:556-560`. `samefile` raises FileNotFoundError on the active file, which does not exist yet, so the save goes out as a plain export. The reconcile in `_commit`'s finally then adopts the result as if another writer had made it.
- 1d2c6455 passes, and so does the `[real/state.json]` control.

**EX4R1-3: an export to a hard link of the active file goes to the active file instead**
- Node: `test_export_aliases.py::test_export_to_hard_link_of_active_file_writes_the_named_target` fails with `problems: ['refused export wrote the active file', 'retry refused: ... generation went backwards ... Restart the server ...']`. On disk the active file is at 2 and backup.json is at 1.
- Cause: `server.py:556-566` sends the save to `authority`, whose `os.replace` breaks the link. Then `server.py:586-590` gives backup.json receipts for generation 2. Its real generation is 1, so every later export or load of it is refused as a rollback until restart.
- 1d2c6455 passes, and so does the plain-copy control.

**EX4R1-4: an unreadable held path A blocks following another writer on B** (per-path evidence)
- Nodes: `test_per_path_reload.py::test_unreadable_held_path_does_not_block_following_writer_on_b[describe_domain]` and `[load_state]` fail with `PermissionError: [WinError 5] ... x\\a.json`. A is an earlier export target; the test makes it unreadable with a deny ACE on its own temp fixture, removed in finally.
- Cause: `library.py:316-324`. `_refreshed_receipts` stats every held key with `samefile` and tolerates only FileNotFoundError.
- 1d2c6455 passes. The control (A deleted) passes at both revisions.

**EX4R1-5: a refused door's observation is lost when an MCP call that started earlier commits** (ruling 3; already present before the range)
- Nodes: `test_observed_race.py::test_refused_observation_survives_a_concurrent_commit[unreadable]` and `[libraryless]`. `revalidate` is paused after building its candidate. During the pause, `load_state(t.json)` is refused on an unreadable or library-less record. Revalidate then commits, t.json is deleted, and `load_state(t.json)` gives `FileNotFoundError` / NOT_TIGHTENED instead of LIBRARY_CORRUPT "Saved library missing".
- Cause: `server.py:597` publishes the candidate's `_observed_state_paths`, which were copied when the operation started, so observations made since then are dropped.
- 1d2c6455 also fails. The sequential control passes.

## 3. Answers

(a) Case, 8.3 folder names, relative and absolute paths, `..`, a trailing separator, a trailing dot and a trailing space all give one key, and a different file never shares that key (`test_spelling_keys.py`, 2 passed). Junction spellings get separate keys, as ruled. The split comes from samefile-based aliasing (EX4R1-1, -2, -3). An export to an alternate data stream passes: it is either refused with no write or written to the stream itself (the node did not record which).

(b) Following another writer refreshes every held spelling (the lane's 1c nodes pass). The server's own writes do not refresh them (EX4R1-1). A reload can also be blocked by an unrelated held path (EX4R1-4).

(c) Observations on a refused door are kept when calls run one after another (prior and lane nodes pass), but not under a concurrent commit (EX4R1-5). A lost A then a fresh B passes, and a true first run is never reported corrupt (lane nodes pass).

(d) With the state path a directory, every one of the 17 registered handlers gives a full envelope with `G6_E_ABSTRACTION_PATH_REFUSED` and "state path is a directory", at startup and mid-session, with no writes. Only `propose_abstraction` and `list_combinators` were allowed to answer normally; the node did not record whether they did. All 34 nodes pass, and they fail at 1d2c6455 as expected.

(e) The junction-alias race is still refused (lane node). The aliasing itself is unsound for hard links and for a first run (EX4R1-2, -3).

(f) 601ebff0: the expected code now comes only from `cause=`, and a named cause must appear in the reply. No weakening found. a3a92843: see suspicion 1.

(g) No regressions. At 271d8fc8 these pass: the lane's repair1 (12) and repair1c (2), and `_review_expose3fu3` alias_evidence 4, observed_paths 6, export_faults 3, r25_refusal_text 3 and lead_note_helpers 2. `_review_expose2fu4/test_controls.py` passes 17. I did not rerun the other prior runners; the lead recorded them GREEN.

## 4. Unreproduced suspicions

1. a3a92843 uses `len({_saved_digests.get(k) ...}) == 1`, which passes if both digests are missing. The lane's 1c node checks that the digests are present; the lead note does not.
2. `_state_key` caches short-name expansions per facade. A short name that is reused after a deletion maps to the new long file. I believe this is correct, but I did not test it.
3. A final-link symlink state path is now replaced by a regular file on save; before the range, the save went to the link's target. Not tested: making symlinks needs privileges.

## 5. Tests the sandbox stopped

- `test_per_path_reload.py` first tried a junction loop. mklink accepted it, but stat reported "not found", so I replaced it with the deny-ACE node above. Nothing is skipped in the final files.
- No WinError 5, socket or pipe problems apart from the deliberate ACE.
