Adversarial review 3: claude/050-w4c-fu, 7b4bc7f8..12fc2d3a

Run from this worktree root, offline:
  python -B tests/_review_w4cfur3/run.py 12fc2d3a
  python -B tests/_review_w4cfur3/run.py 7b4bc7f8 -k "destination_changes_after_preflight or run_ledger_stat_error"

Each invocation git-archives the named revision into a unique folder here and
asserts that production imports come from that snapshot. Prior reviewers' source
files are copied unchanged for regression evidence; they are not this review's
output. Original test fixtures substitute offline review execution, protected
scanning, frame manifest persistence and the documented Windows home-copy seam.
ProjectRecord, writer storage, receipt journals, state chains and OS mutexes are
real. All exports, temp homes and logs stay here. Ordinary mkdir fixtures inherit
ACLs; permissions are never changed. G6_CLAUDE/G6_CODEX name a missing program.
The final runner disables third-party pytest plugin autoload. No model, network,
host-agent program, production edit, prior-review edit or commit is used.

1. Verdict

CHANGES REQUESTED. Two must-close paths still settle unknown approval history as
void and create two approved events for one receipt.

Final head run (head-final.log/xml): 9 failed, 24 passed.
Baseline comparison (base-final.log/xml): 3 failed, 9 passed, 21 deselected.
The nine selected baseline passes are six directory-change schedules and three
completed-journal metadata-error controls. The three failures are pending-journal
run-ledger metadata errors, not a repair-2 regression.

Prior regression evidence, unchanged: regressions.log/xml records 122 passed,
5 deselected; regression-surface.log records the separately selected wiring check
passing. Together these are 123 distinct passing checks, with four known-limit
nodes excluded (two head-move schedules, failed reload, direct consent writing).
The main regression run also includes every repair-2 test (13 passing).
Commands used:
  python -B tests/_review_w4cfur3/run.py 12fc2d3a --regressions -k "not head_move_after_reload_before_ours and not failed_reload_is_closed and not a_receipt_written_without_the_dialog and not some_surface_reaches_the_between_round_calls"
  python -B tests/_review_w4cfur3/run.py 12fc2d3a --regressions -k some_surface_reaches_the_between_round_calls

2. Findings

F1 / P1 / MUST-CLOSE: directory readability is checked before, rather than by,
the scan that authorizes voiding the pending destination.

Nodes (all in tests/_review_w4cfur3/test_probes.py):
  test_destination_changes_after_preflight[file-tasks]
  test_destination_changes_after_preflight[file-task]
  test_destination_changes_after_preflight[file-runs]
  test_destination_changes_after_preflight[missing-tasks]
  test_destination_changes_after_preflight[missing-task]
  test_destination_changes_after_preflight[missing-runs]

Failure: test_probes.py:93, assert len(events) == 1; actual 2 == 1.
Calls at test_probes.py:144. All six fail on 12fc2d3a and pass on 7b4bc7f8.

Reproduction: end approve after the real original record appends its event but
before the pending journal is completed or an approval row is written. Retry from
another project. After the last preflight directory listing finishes, rename
tasks, the named task, or runs aside; optionally put a file there. No reader return
value or ledger byte is changed. The original record's tasks()/runs() now returns
empty instead of raising. The retry approves, consumes the receipt and rebinds the
journal to the second project. Restore the saved directory: both real records
contain approved events for the same receipt.

Cause at head: src/g6/harness/improvement.py:196-198 discards the directory lists
and then performs a separate, permissive _approval_events scan. That calls
src/g6/harness/workflow/record.py:288 or :292-293, whose non-directory result is
empty history. improvement.py:213-224 treats it as a void destination and replaces
the locator before writing another approved event at :227.

Baseline qualification: 7b4bc7f8 has no preflight. In these identical tests, the
scheduled change after the first runs enumeration occurs during its actual scan,
so the subsequent per-file validation raises and it refuses. These six passes do
not assert that every differently scheduled directory race at baseline is safe.

F2 / P1 / MUST-CLOSE: a run-ledger existence probe swallows an OSError as absence.

Nodes (same file):
  test_run_ledger_stat_error_is_not_absence[pending_with_event-PermissionError]
  test_run_ledger_stat_error_is_not_absence[pending_with_event-OSError]
  test_run_ledger_stat_error_is_not_absence[pending_with_event-FileNotFoundError]

Failure: test_probes.py:93, assert len(events) == 1; actual 2 == 1.
Calls at test_probes.py:213. All three FAIL on both 12fc2d3a and 7b4bc7f8.
This is an unclosed pre-existing failure of the claimed unknown-history rule.

Reproduction: retain the original real pending approval and all its ledger bytes.
Let directory checks and _run_ids' regular-file validation succeed. During the
real ProjectRecord._read, inject EACCES, EIO or ENOENT from os.lstat of that run's
ledger. The scheduling wrapper calls the original reader and returns its result
unchanged; no fake empty history is supplied. Retry from a second project.
Restore normal metadata reads: the original ledger is byte-for-byte unchanged,
yet a second approved event has been appended and the receipt consumed.

Cause: src/g6/harness/workflow/_store.py:157 uses os.path.lexists, which suppresses
OSError (including PermissionError) as False. Chain.entries at :231-232 returns
[] before entering the guarded open. ProjectRecord.runs/events and improvement's
_approval_events propagate that empty history. The new folder preflight never
establishes run-file readability; improvement.py:198/:213-224 still voids it.
Completed-journal variants pass: an empty result cannot validate their locator,
so they refuse and recover correctly once the injected failure is removed.

3. Answers to (a)-(d)

(a) The run-file existence reader still swallows OSError: F2. Run-file read_bytes
errors (PermissionError, generic OSError, FileNotFoundError), malformed JSON and a
run file replaced by a directory all refuse without consuming consent. Their
restored-readable retries reuse the original event exactly once. Static directory
damage from review 2 is repaired; prior tests supply regression evidence for it.

(b) The gap between the three directory lists and _approval_events is real: F1,
with real renames of each of the three folder levels, both file and missing forms.

(c) Actual refusals in the passing controls leave the journal bytes and state rows
unchanged; reading state reacquires the real mutex, and subsequent approval retries
also reacquire the harness mutex. Readability restored yields one approval row and
one approved event, followed by invalid on a second retry. This holds with and
without an original event and with a completed journal. F1/F2 bypass refusal:
they instead approve, change the locator, consume consent and duplicate the event.

(d) A completely empty, listable destination settles and writes in the current
project; a closed original session is not reopened. Pending-with-event and
completed-entry recovery reuse the original event after close. A different receipt
and decision in another project still approves while the earlier receipt's tasks
directory is a file; the earlier pending journal stays byte-for-byte unchanged.
No new false refusal or unrelated-project block reproduced.

4. Unreproduced suspicions

None asserted beyond the reproduced cases. Actual ACL changes and machine power
loss were not exercised. The directory races use physical renames; the stat/read
failure cases use deterministic injected filesystem errors, not permission edits.
The stated head-move, failed-reload, directly-written consent and receipt-matching
limits are not findings.

5. Tests the sandbox stopped

None in the new review runs. No WinError 5, temp ACL workaround requiring changed
permissions, or production-lock substitution was needed. Ruff and AST syntax
checks pass for this review's Python source. Production and earlier reviews are
unchanged. This workspace's existing .git/info/exclude ignores tests/_review_*/;
the new source is present on disk despite not appearing in normal git status.
