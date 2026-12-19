# Review 1 of research-comp-fu3 (905fd996..6f21db9d)

Rerun: `python tests/_review_rescompfu3r1/run_review.py REV [--suite _review_<dir> | --suite <tests/research name>]`. Production comes from a git-archive snapshot of REV. Each run gets fresh home, config, codex and temp folders under `runs/<n>/`. Per-node limit 25 s, per-file limit 300 s.

## 1. Verdict

**NOT ACCEPTED.** I found 7 findings: 94 test nodes, all failing on 6f21db9d. Every assertion fails for its intended reason; there are no harness errors at the tip. The prior review suites show no regression.

## 2. Findings (all in `test_adversarial.py`)

**F1. A stop after `os.open` leaks the descriptor and leaves the scratch with no marker (16 nodes).**
- Test: `test_stop_after_os_open_leaks_no_descriptor_or_unmarked_scratch[inner-after-open|mkstemp-return-*-*]`
- Failure: `descriptor allocated by os.open leaked: live=[11]`
- Cause: component.py:1024-1031. The guard takes the fd only when mkstemp's result is assigned. A stop between `os.open` in `tempfile._mkstemp_inner` and that assignment loses the fd and the name. Two examples: the eval breaker after the CALL, or Ctrl-C.
- 905fd996: also fails (pre-existing).
- Must-close under ruling 4 ("guarded from os.open"). The fix is to call `os.open` directly with the guard already armed.

**F2. An empty marker lingers and blocks all research (6 nodes).**
- Test: `test_empty_marker_never_lingers_or_blocks_research[empty-file|writer-interrupted-python|mcp|doctor]`
- Failure: `an empty marker blocks research: ('blocked-escalated', 'G6_E_RESEARCH_CLEANUP_FAILED')`; doctor gives `('fail', ...)`.
- Cause, the write: component.py:745-760. `_keep_pending` writes in place with `open("w")`; there is no temp file and rename. A stop during all 3 write attempts, or a kill after the open, leaves a 0-byte marker.
- Cause, the read: component.py:864 and 917-922. An unreadable marker raises `_Refused` on every later call, including `ops` and `help` (component.py:1331) and doctor. Nothing ever removes it.
- 905fd996: fails (no marker mechanism existed then).
- Must-close (ruling 3: "an empty marker never lingers").

**F3. Cleanup closes a descriptor number someone else reused (10 nodes).**
- Test: `test_reused_descriptor_number_is_never_closed[*-python|mcp]`
- Failure: `cleanup closed a descriptor number another owner had reused`
- Cause: component.py:687-692. `_RawClose` records the fd identity lazily, at its first close attempt, not at allocation. If fdopen's own error path (or a dropped stream) closed the fd and another thread got the same number, `raw_close` records the new owner's identity and closes that file.
- 905fd996: also fails (pre-existing).
- Must-close under (c). Reaching it needs a concurrent opener, which the test simulates.

**F4. Stream close runs 4 physical attempts in one call (8 nodes).**
- Test: `test_stop_between_close_attempts_keeps_three_attempt_bound[*-python|mcp]`
- Failure: `physical close attempted 4 times in one call (bound 3)`
- Cause: component.py:452-453 and 549-553. A stop arriving after a close failure, before `self._failed_close = True` runs, leaves the flag False. `_OwnedStream.__exit__` then reruns the full 3-attempt loop.
- 905fd996: not applicable (the line does not exist there).
- Must-close (ruling 1, bound of 3).

**F5. A stop at the marker step's entry leaves the scratch with no durable marker (48 nodes).**
- Test: `test_stop_at_marker_step_entry_leaves_no_unrecorded_scratch[finally-path|finally-close-pending|keep-pending-folder-none|write-stop-*-*]`
- Failure: `scratch remains with no durable pending-cleanup marker: ['tmp….jsonl']`
- Cause: component.py:1060-1070 and 739. The marker step has no per-step state or entry retry. A stop before the write is ranked by `_cleanup_io`: it is suppressed if a stop is already in flight, re-raised if not. Either way the marker is never written.
- Both cases hold: the first stop is re-raised with its identity, or the single stop is raised.
- For `keep-pending-folder` the record exists only in the in-memory `_PENDING_RESEARCH`, which is lost when the process exits.
- 905fd996: not applicable.
- Must-close (rulings 3 and 5: a stop at entry is not an attempt).

**F6. Another process's marker disables research here (4 nodes).**
- Test: `test_foreign_live_owner_marker_does_not_disable_research[help|echa_verify_ledger-python|mcp]`
- Failure: `a live foreign owner's marker refuses help in this process: ('blocked-escalated', 'G6_E_RESEARCH_CLEANUP_FAILED')`
- Cause: component.py:899-900 and 919-922, reached from 1018 and 1331. One pending marker held by another live G6 process sharing G6_HOME blocks every research op in this process, `help` and `ops` included. For example, a Claude Code MCP server and a Codex MCP server.
- 905fd996: passes, so this range introduced it (regression).
- Must-close (owner direction: no functionality present but not accessible). The `_answer(cleanup_failed=…)` warning card already exists for this case.

**F7. Two completers racing on one marker: the loser refuses the call (2 nodes).**
- Test: `test_marker_completed_concurrently_is_not_a_failure[python|mcp]`
- Failure: `a marker another process completed refuses this call: ('blocked-escalated', 'G6_E_RESEARCH_CLEANUP_FAILED')`
- Cause: component.py:861 and 917-922. A marker that vanishes between `glob` and `plain_file` is treated as a failure.
- 905fd996: not applicable.
- Must-close (small): a missing marker means the work is done.

## 3. Answers

**(a) Stops at every point.** Every stop type re-raises the first stop with its identity in every probe. Two gaps break the rule:
- F4: a stop between attempts breaks the bound.
- F5: a stop at the marker step leaves the scratch unrecorded.

The prior fu2r1, fu2r2 and fu2r3 matrices pass: 135, 63 and 25 nodes.

**(b) The marker.**
- It is not written atomically (F2), and it is written after the risky step, not before it.
- A truncated or empty marker blocks research permanently, and doctor cannot clear it (F2).
- A live foreign owner's marker blocks research in other processes (F6).
- Concurrent completion produces a spurious refusal (F7).
- A marker naming a path through a link is refused by `refuse_links` and lingers. That is safe, but it blocks like F2.
- No marker is left after a successful call.

**(c) The descriptor guard.** The window between `os.open` and the assignment is unguarded (F1). The fd identity is recorded too late (F3). I saw no double close in the probes.

**(d) The bound.**
- Within one call, the bound is exceeded only through F4.
- Across calls, an undeletable marker gets 3 attempts on every call indefinitely. Each of those calls is refused, which is F6's availability problem again.
- Recovery runs once per call.

**(e) The lead notes.**
- 3cff15a3 asserts "at most three" attempts, which matches the ruling.
- 6f21db9d is stricter than the earlier version: exactly 3 unlink attempts and no marker.
- Neither is weaker than the rulings. Both probes still reach the behaviour: the cleanup-entry trace fires and state is asserted.

**(f) Regressions at 6f21db9d.**
- r2 and the fu2r1 to fu2r3 suites are all green.
- r1 has 3 failures and r3/r4 one each; these are the stated limits (r1's three ledger nodes, `test_real_mcp_transport_storage_conflict`).
- fu1 has 8 failures: `test_benign_nonpath_content_is_retained` (6 nodes) and `test_mcp_exception_detail_also_masks_paths` are stated limits. `test_mcp_tool_names_and_invoke_schema_pins` fails on `FastMCP.get_tools` missing (the FastMCP environment).
- fu2, fu3 and fu4 each fail `test_g6_invoke_registration_pins` on the same `get_tools` error. The same failure occurs at 905fd996, so it is the environment, not this range.

## 4. Unreproduced suspicions

- A process killed during the cleanup steps leaves a scratch file with no marker, because the marker is written only after the steps fail. A faithful test needs a child process, which the harness forbids.
- PID reuse: a dead owner's pid taken by an unrelated live process keeps the marker, and the F6 block, until that process exits.
- `_recover_pending_journal` rewrites every in-memory entry before the per-marker loop (component.py:851-853). One unwritable pending folder makes every call fail before any marker is replayed.
- `_RawClose` raises EBADF after it has proved the fd closed. That adds a spurious `G6_E_RESEARCH_CLEANUP_FAILED` note.

## 5. Sandbox-stopped tests

None of mine. Among the prior suites, `test_real_mcp_transport_storage_conflict` was stopped by the process/socket gate; it is a stated limit.
