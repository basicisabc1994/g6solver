Adversarial review 1: claude/050-w4c-fu, 7a211b9a..a476c9f4

Run from the worktree root, offline:
  python -B tests/_review_w4cfur1/run.py a476c9f4
  python -B tests/_review_w4cfur1/run.py 7a211b9a

The runner loads src AND the existing test kit from git archive of the named
revision, asserts the g6 import destination, and keeps exports, temp homes and
subprocess state below this directory. G6_CLAUDE/G6_CODEX name a missing path.
No production code or prior review was edited. No permission/lock bypass, model
call, network call or commit is involved. These review folders are gitignored by
the existing repository settings; the reproduction sources remain on disk.

Prior regression evidence (not this review's findings):
  python -B tests/_review_w4cfur1/run.py a476c9f4 --regressions -k "not a_receipt_written_without_the_dialog and not some_surface_reaches_the_between_round_calls"

The exclusions are existing stated limits: same-user direct consent and the
absence of a new tool/hook entry for the Python recording functions. 74 passed.
regressions.xml retains the run. The tests/harness/test_improvement_fu.py and
test_improvement_repair3.py nodes all passed with ordinary-directory temp fixtures.

1. Verdict
   Changes requested: two must-close defects in the global approval journal.
   F1's missing/off guard and F3's completed-before-state-lock movement tests pass.

2. Findings and reproduced limits
   Node prefix for every node below: tests/_review_w4cfur1/test_probes.py::

   Must-close, P1: completed journal entries bypass history validation.
   Node: test_completed_journal_does_not_bypass_record_validation[unreadable_history]
   Failure: test_probes.py:109, approved != blocked.
   After the real event is appended and the process crashes before the approval
   row, corrupt the original run. ProjectRecord.events() demonstrably refuses it.
   Retry still returns duplicate/approved and consumes the receipt, because the
   completed journal reference skips the history read entirely.
   Cause: src/g6/harness/improvement.py:182-186, before the reader at :193.
   Baseline 7a211b9a: passes the same unreadable-history test (returns blocked).
   Additional nodes [wrong_project] and [wrong_seq] fail at :109 on a476c9f4;
   they demonstrate that a journal can name a project with no matching event or
   a nonmatching sequence and still be accepted. Baseline skips those two because
   it has no journal. These tests do not require gate/candidate/generation matching.

   Must-close, P2: a pending destination strands an unused receipt.
   Node: test_pending_journal_can_retry_after_original_session_closed
   Failure: test_probes.py:137, blocked != approved; missing=('session_closed',).
   Crash after the pending journal write and before any approval event. Close
   the original session using Frame.close(). Retry from a healthy open session
   in another project: the unused receipt is forced into the old closed session.
   Cause: src/g6/harness/improvement.py:180-181 reuses the original boundary;
   :206 writes to it even after its history scan found no approved event.
   Baseline 7a211b9a: passes. No event or row existed at the crash point.

   Limit: concurrent movement after the reload can still use a stale snapshot.
   Nodes: test_head_move_after_reload_before_ours_is_not_cached[activation]
          test_head_move_after_reload_before_ours_is_not_cached[rollback]
   Failure: test_probes.py:231, approved != invalid, both nodes.
   A separate interpreter completes a real surface activation/rollback after the
   state-locked reload and before _ours reads recorded_versions. The latter reads
   the new versions file but filters it through the earlier cached store snapshot.
   Cause: src/g6/harness/improvement.py:766-767; recorded_versions in
   src/g6/metaharness/api.py:178 uses store.versions(), which uses cached entries.
   Baseline 7a211b9a: both fail (approved). This is a snapshot-at-reload limit,
   distinguished from the repaired completed-before-state-lock interleaving.

   Limit: reload errors propagate rather than returning a closed Outcome.
   Node: test_failed_reload_is_closed_and_releases_mutex
   Failure: test_probes.py:163, LedgerCorrupt: line 6: not valid JSON.
   Cause: src/g6/harness/improvement.py:766 calls ChainLedger.reload without an
   exception-to-Outcome boundary. src/g6/core/ledger.py:204 rejects damaged disk.
   Baseline 7a211b9a: fails at :164 by approving from its cache instead.
   On a476c9f4 no approval event/row is written and the state mutex is released;
   therefore this is an error-handling limit, not an unsafe approval finding.

3. Answers to (a)-(d)
   (a) The pre-lock cache was repaired. _ours still filters a separately read
       versions file through the most recently reloaded store snapshot; see the
       after-reload movement limit above. Reload corruption raises, without
       poisoning the mutex or consuming consent.
   (b) Completed journal references bypass history validation; pending entries
       can strand unused receipts. Two projects racing the first journal write
       produced one approved event/row. Replacement failures at both pending and
       completed writes were recoverable; unreadable JSON journals fail closed.
       Ordinary crash retries and subsequent approvals do not consume twice.
   (c) The missing/off result check still precedes the approval row/consumption.
       F1 regressions pass. The completed-journal shortcut can synthesize a
       successful duplicate without actually validating the typed record.
   (d) No harness/state lock inversion, nested state lock, or _held-under-state
       call was reproduced. Reload, journal lookup and journal replacement hold
       the state mutex; the harness operation was released. Real lock-order,
       activation recovery and rollback regressions pass.

4. Unreproduced suspicions
   No additional suspected defect is asserted. OS power loss and filesystem
   durability beyond injected replacement failures were not simulated.

5. Tests the sandbox stopped
   Initial regression setup hit WinError 5 in pytest's default mode-700 basetemp:
   all five nodes of tests/harness/test_improvement_repair3.py and all six nodes
   of tests/harness/test_improvement_fu.py. Ordinary mkdir-based temp fixtures
   (as in review 3), globally registered by this runner, let all 11 run and pass.
   No ACL changes or production storage/lock patches were needed. No new probe
   remains sandbox-blocked. The tests and original regression sources are kept.
