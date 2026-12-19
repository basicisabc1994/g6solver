# Review 3 of research-comp-fu3 (cd14cb8a..be122d69, fu3 repair 3)

Rerun: `python tests/_review_rescompfu3r3/run_review.py REV [--suite S]`, as in review 2 (snapshot of REV, fresh folders per run, 25 s per node, 300 s per file). `compare_runs.py` diffs the regression junit results.

## 1. Verdict

**ACCEPTED, apart from one minor finding (R3-1), which is new in this range.**
- F1 is closed with the real file system: 4 racing sweepers over 120 nested dead runs, legacy delete-pending directories and held handles.
- F2 is closed: a 112-node matrix of ranking and notes passes.

Mine at be122d69: 124 nodes, 121 pass and 3 fail (R3-1). At cd14cb8a: 21 pass and 103 fail (the F1 and F2 behaviour). R3-1 passes there.

## 2. Findings

**R3-1. Storage that cannot be reached counts as "removed by a peer", so doctor reports clean while the dead run remains (3 nodes). Minor. Either the lead rules it a limit, or it gets a one-line fix.**
- Test: `test_unreachable_storage_enoent_is_not_absence[BAD_NETPATH|BAD_NET_NAME|INVALID_DRIVE]`.
- Failure: `dead run still present but doctor reports it clean: ok: no abandoned research scratch; live and unknown owners are left alone`.
- Cause: component.py:473. CPython maps Windows errors 53 (BAD_NETPATH), 67 (BAD_NET_NAME), 15 (INVALID_DRIVE), 161 and 206 to `errno.ENOENT`. The test checks this mapping first. A failed `rmtree` on a mapped network or removable home (which passes the lexical drive gate), followed by an lstat that cannot reach the storage, returns True. The run is then neither removed nor pending, and doctor.py:362-364 says "no abandoned research scratch". This breaks the ruling's "never clean".
- The injection is fault-based: real `OSError(None, msg, path, winerror)` objects, with no mapped drive created.
- cd14cb8a: passes there, because it reported FAIL instead. This is a regression from the range.
- The effect is transient: once the storage returns, the next sweep finds the run.
- Fix: on Windows, treat ENOENT as absence only when `winerror` is None, 2 or 3.

## 3. Answers

**(a) PENDING.** These nodes pass with real file system states:
- `test_real_held_file_is_pending_then_a_later_sweep_resolves_it`: a handle without delete sharing gives a real WinError 32. Doctor shows `warn ... 1 unresolved` twice, then "swept 1" once the handle closes, then ok.
- `test_real_persisting_delete_pending_dir_is_warning`: legacy FileDispositionInfo keeps the name listed, and doctor warns.
- `test_real_delete_pending_released_during_recheck_is_peer_absence`: the name is released 0.3 s into the recheck, and nothing is left unresolved.

Pending is never FAIL. Apart from R3-1 it is never reported clean. It never blocks research: 25 pending runs leave both doors `qualified-draft` in under 3 s.

A permanently undeletable dead run warns forever, and doctor cannot tell it from a transient one. Each ledger call then waits up to 1 s. Both follow the ruling.

**(b) Bounded recheck.**
- One `deadline` is taken from `time.monotonic` and shared across the sweep. Each run gets at most 11 lstat calls. After the deadline, each further run gets one lstat. The measured time for 25 runs is under 3 s.
- A slow lstat is not bounded, but that is inherent to the call.
- The recheck path is always `folder/<name from iterdir>`. lstat never follows the final component: `test_recheck_on_swapped_junction_does_not_follow_or_delete` swaps the run for a junction to an outside folder mid-removal. It counts the run pending, and the outside file survives.
- A name that is too long cannot reach the recheck, because the lstat at line 512 fails first. Only the classes in R3-1 are misread.

**(c) Races.**
- `test_racing_sweepers_at_scale_never_fail[sweep|doctor]` passes: 4 threads over 120 runs of 3 levels, every run removed exactly once, pending 0, no FAIL.
- The lead's live-owner nodes and review 2's 21-node owner probe pass, so no live owner is swept.

**(d) F2.** `test_cleanup_failures_ranked_then_noted_once_each` passes all 112 nodes. The axes are:
- body: none, RuntimeError, KeyboardInterrupt, SystemExit;
- close: none, PermissionError, KeyboardInterrupt, CancelledError;
- rmtree: none, PermissionError, ValueError, KeyboardInterrupt, SystemExit, CancelledError, GeneratorExit.

In every node:
- the first stop escapes as itself, otherwise the PathRefused or the first exception escapes;
- there is exactly one note and one log per cleanup failure, in order, each naming its own type;
- the `_g6_research_cleanup_failed` flag is set exactly when a cleanup failure occurred.

At cd14cb8a, 95 of these nodes fail (duplicate or mislabelled notes).

**(e) Doctor and MCP.**
- `test_doctor_pending_text_and_structured_forms` passes: the status is `warn` in both the structured and the text form, there is no `[FAIL]`, the text does not say "G6 is ready.", and no home path appears.
- The summary line calls the warning "optional extras". That wording predates this range.
- The g6_invoke pins are unchanged, and both doors are covered above.

**(f) Regressions.** I ran all 30 prior suites (18 lead, 12 reviewer) at both revisions. **No node fails at be122d69 that passes at cd14cb8a.**
- fu3r2: 117/117 at head, against 107/10 at cd14cb8a.
- The lead's fu3_repair3: 23/23.
- These failures are node-for-node the same at both revisions:
  - r1 3, r3 1, r4 1, fu1 8, fu2 1, fu3 1 and fu4 1 are the stated limits and the `get_tools` pins;
  - test_research_component has 2 failures;
  - repair1 (30) and repair2 (105) are stopped by the harness's process gate;
  - fu_repair2 has 12 `test_unavailable_home_is_component_storage_refusal` failures, which I did not re-diagnose.

## 4. Unreproduced suspicions

- Pre-existing (component.py:512-514): if storage becomes unreachable after `iterdir`, every later dead run is skipped as "unreadable" instead of being counted pending. Doctor can then say clean. Proving it needs a real network home.
- `_note_cleanup` swallows a stop that a logging handler raises (by design since fu2r1). Rule 5 territory; not probed.

## 5. Tests the sandbox stopped

None. The delete-pending and junction fixtures were created inside each test's own temp folder, and no ACLs were changed.
