# Review expose3fu3 (fu3 review 3), range f67ec73c..95e00dcb

## 1. Verdict

**Not ready.** There are two must-close product findings, one test-only must-close, and two items for the lead to rule on.

The per-path rule holds for plain paths, and so do the R2-5 text and export-fault recovery.

To rerun: `python tests/_review_expose3fu3/run_snapshot.py REV [--target FILE]`.

## 2. Findings

**EX3R3-1 [MUST-CLOSE]: under an 8.3 alias, a saved active file that is deleted is served as a first run.**
- Node: test_alias_evidence.py::`test_8dot3_alias_of_saved_active_file_stays_evidence_after_deletion`, :52.
- Setup: ABSTRACTION_MCP_STATE is `LONGST~1.JSO`, the short name of longstatefile.json. The test restarts, makes an in-session write (generation 2), then deletes the file.
- Failure: the leaderboard comes back `qualified-draft` with the old entries and `generation_used: 2`. It should be LIBRARY_CORRUPT. Live state and disk have split.
- Cause: evidence is keyed by `normcase(realpath(...))`. While the file exists, the short name resolves to the long name (server.py:217, library.py:289). Once the file is gone it stays `longst~1.jso`. That key was never observed (library.py:238-241), so the code finds no evidence.
- At f67ec73c the node also fails, but as a refusal: NOT_TIGHTENED with `FileNotFoundError`. Head turns that refusal into a normal serve.

**EX3R3-2 [MUST-CLOSE]: a state file read by a refused save_state export is not kept as evidence.**
- Nodes: test_observed_paths.py::`test_state_file_observed_by_a_refused_door_is_evidence_after_deletion[save_state-libraryless|save_state-unreadable]`, :37.
- Sequence: save_state("t.json") reads t.json and refuses it. In the libraryless case it refuses with LIBRARY_CORRUPT "Saved library missing". Then t.json is deleted, and load_state("t.json") returns NOT_TIGHTENED `FileNotFoundError` with an absolute path.
- The `load_state-*` twins pass, because `_Operation(load_path)` marks the live facade (server.py:388-389).
- Cause: export's `_check_saved_state` marks only the candidate (library.py:601, :245-246), and the refused candidate is discarded (server.py:546-564). An unreadable target is never marked at all (library.py:593-596).
- f67ec73c: all four variants fail.

**EX3R3-3 [MUST-CLOSE, test-only, lead note 00898e43]: `tests/_review_expose2fu2/fu2r2_support.py:58/:71` still takes the expected code from the reply under test.**
- 00898e43 edited this helper but did not remove that. test_fu2r2.py:94 calls `blocked(reached[0], "leaderboard")` with no cause for bad-generation and partial-json, so a bad-generation startup answered NOT_TIGHTENED would pass.
- Nodes: test_lead_note_helpers.py :29 (blocked() takes no `cause`) and :35 (DID NOT RAISE on that mutant).
- Both also fail at f67ec73c.
- The same pattern remains in `_review_expose2fu3/support.py:56` and `_review_exposefu2/test_review.py:56`.

**EX3R3-4 [LEAD TO RULE]: when the server switches from a lost active A to a fresh B, B's refusal carries NOT_TIGHTENED.**
- Node: test_observed_paths.py::`test_switch_from_lost_a_to_fresh_b_keeps_the_corrupt_code`, :76.
- Sequence: A was written, deleted, and refused LIBRARY_CORRUPT. Then B is configured. B's leaderboard is NOT_TIGHTENED "Saved evidence cannot be confirmed; repair or restore the current state file".
- By the ruling B is a first run with nothing to repair: either B should serve, or the code is wrong.
- Cause: A's quarantine `_disk_error` stays set (library.py:371-375). B's refresh returns False (:292-293), so `_read_library` raises the plain ValueError (server.py:291-292 → :704).
- f67ec73c fails earlier, at :70 (old missing-file code).

**EX3R3-5 [LEAD TO RULE, low]: a folder at the state path makes a true first run corrupt.**
- Node: test_observed_paths.py::`test_directory_at_state_path_is_not_a_library_evidence`, :51.
- Sequence: a folder sits at the configured path at startup and is later removed. The leaderboard is then LIBRARY_CORRUPT "Saved library missing", although no state file ever existed.
- Cause: `os.path.exists` is true for a folder (library.py:234-236).
- Passes at f67ec73c.

## 3. Answers

**(a)** These cases all behave as ruled: no file, version-only, generation 0, positive generation without a library, a token without a file, deleted in session, and A→B→A. So do my controls (long name, dangling junction, load_state twins).

Aliases fail in two ways:
- An 8.3 alias loses its evidence on deletion (EX3R3-1).
- After a junction under the configured path is retargeted to an empty folder, the path is served as a first run: `test_junction_retarget_under_configured_path_keeps_its_evidence`, :88. It fails at both revisions. I file this under EX3R3-1, but the lead may rule it a path switch.

"Corrupt" hit a true first run only in EX3R3-5.

**(b)** test_r25_refusal_text.py passes 3/3 at head. Both doors refuse, for a subfolder target and for an active file that another process rolled back. Each refusal names the receipt and the file's basename, contains no absolute path, and a restart retires it. All three fail at f67ec73c, which used the old text.

**(c)** The 34 code-split nodes from review 2 pass. The exceptions are EX3R3-4, where a corrupt cause surfaces as NOT_TIGHTENED, and EX3R3-2, where a lost observed file is NOT_TIGHTENED.

**(d)** test_export_faults.py passes 3/3 at head. On a first run with unsaved work, I injected a fault before rename, after rename, and on the receipt reread. Each time: no quarantine, unsaved entries kept, and a later export, write and load_state(backup) leave live state and disk equal. All three fail at f67ec73c (EX3R2-1).

**(e)** EX3R3-3. In the lane-note edits, each cause passed matches its scenario, and I found no ruling-weaker assertion in b0e0a501, a2df9979 or 95e00dcb.

**(f)** No regressions in what I ran at head: repair3 (40), repair3c (4), review 2's rule3/first-run/code-split (43). The other runners rest on the lead's GREEN.

## 4. Unreproduced suspicions

- The R2-5 text names `os.path.basename` of the normcased key, so `Backup.JSON` is reported as `backup.json`.
- FileNotFoundError refusals carry absolute paths (pre-existing).
- An active file recreated empty at a lower generation gets the R2-5 refusal; its restart step then loads it as a normal library (within the R2-5 limit, close to rule 3).

## 5. Tests the sandbox stopped

None.
