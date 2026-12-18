Adversarial review 2: claude/050-w4c-fu, a476c9f4..7b4bc7f8

Run offline from the worktree root:
  python -B tests/_review_w4cfur2/run.py 7b4bc7f8
  python -B tests/_review_w4cfur2/run.py a476c9f4 -k pending_unreadable_destination

Production and the original fixture kit are exported by git archive of the named
revision. The runner asserts the production import destination. Exports, temporary
homes, logs and subprocess files stay under this folder. G6_CLAUDE and G6_CODEX name
a missing program. The existing offline fixture substitutes review execution,
protected scanning, frame manifest persistence and Windows home snapshot copying.
ProjectRecord, typed writes, sequence allocation, storage and OS mutexes are real.
Ordinary mkdir-based temp fixtures inherit directory ACLs; no permissions change.
No production or prior review file was edited. No network/model call or commit.

1. Verdict

Changes requested: one must-close regression in pending-journal settlement.
Main head run: 23 passed, 2 failed (head-final.log/xml). The two failing nodes were
then rerun after adding compact state/journal observations: 2 failed
(head-finding.log/xml). The same final two tests pass on a476c9f4
(base-finding.log/xml). Other baseline failures are the previously repaired defects,
not findings in this review (base.log/xml).

Prior regression evidence, unchanged and not review 2 output:
  python -B tests/_review_w4cfur2/run.py 7b4bc7f8 --regressions -k "not head_move_after_reload_before_ours and not failed_reload_is_closed"
60 passed, 3 deselected (regressions.log/xml). This selects review 3, follow-up
review 1, test_improvement_fu.py and test_improvement_fu_repair1.py. The exclusions
are the explicitly stated limits. Earlier review folders remain unchanged.

2. Finding

P1 / MUST-CLOSE: an unreadable original destination is voided as if it were empty.

Nodes:
  tests/_review_w4cfur2/test_probes.py::test_pending_unreadable_destination_is_not_void[tasks_file]
  tests/_review_w4cfur2/test_probes.py::test_pending_unreadable_destination_is_not_void[runs_file]

Failure: test_probes.py:186, assert len(events) == 1; actual 2 == 1.
Observed on 7b4bc7f8: approved_events=2, approved_rows=1, the receipt consumed,
and the journal rebound to the retrying project.
a476c9f4: both tests PASS, so this is a repair-1 regression.

Reproduction: crash after the real original ProjectRecord appends an approved
event, before the pending journal is completed and before the approval row. Move
the original tasks directory (or the named task's runs directory) aside, putting a
regular file in its place. The original event's bytes are retained unchanged.
Retry through approve from a second real project. Restore the original directory
and read both real records: they contain two approved events with the same receipt.
This is structural record damage, not an intentionally empty original record,
a fabricated consent receipt or changed gate/candidate/generation matching.

Cause at 7b4bc7f8:
  src/g6/harness/workflow/record.py:288 and :292 silently return no tasks/runs when
  the expected directory is a regular file.
  src/g6/harness/improvement.py:192 receives an empty scan; :207 treats this as
  proof that the pending destination has no event, then :218 replaces it and :221
  writes into the second project. The exception handler cannot help because the
  reader returned an empty list, rather than raising.

Settlement must establish that the named destination is structurally readable
before treating an empty scan as permission to void it. Damaged paths should give
the blocked/unreadable outcome without a new event, row or receipt consumption.

3. Answers to (a)-(d)

(a) The stated locator bindings pass: changed task, run, event id, sequence,
another receipt and an event physically in another project all cause refusal.
Injected OSError, RuntimeError, RecursionError and MemoryError from the original
ProjectRecord reader are caught for both completed and pending entries. State is
unchanged; reading state reacquires the real mutex; restoring the reader permits
one duplicate event and approval row. No uncaught ordinary reader error reproduced.

There are additional metadata observations, not relied on as findings: explicit
direct ledger rewrites can change the occurrence/invocation, actor to none, or
remove w_version, while retaining the approved result and receipt. Recovery then
accepts the event. test_exploratory.py preserves these nine stronger-policy probes;
run with run.py REV --exploratory (9 failed at head, exploratory.log/xml). These
rewrite/re-hash the recorded approval itself, rather than demonstrating another
supported approval request or receipt being adopted. They require an additional
history-integrity/metadata policy to count as defects; the verdict does not use
their stricter assertions. No gate/candidate/generation mismatch is reported.

(b) The unreadable-directory settlement failure is the finding above. When reads
actually raise, settlement fails closed. Two separate interpreters, both past the
harness operation and racing the state lock from two projects, produce one approved
and one invalid result, with exactly one approved event and row. This passes for
both a genuinely unused pending destination in a closed session and a pending
destination whose original event was already appended. No atomic-replacement race
or write into the closed original session reproduced in the healthy cases.

(c) The no-journal fallback refuses a foreign project's file copied into the
caller's run. It legitimately recovers a same-receipt approval from an older run
of the caller's project. Cross-run reuse of that receipt is the intended recovery,
not a stale-head finding. No foreign-project or wrong-receipt adoption reproduced.

(d) The lead note adds a real ledger fixture, including run_started, without
altering assertions. It corrects the original project's missing durable evidence;
it does not weaken the exactly-one assertion. Independent tests use real records
from the start. An additional subprocess calls os._exit(73) after the real event
append (pending journal) or before the state row (completed journal). At both
points a retry in another project yields one approved event and one row, with the
original event id, and activate remains usable. Both actual-exit nodes pass.

4. Unreproduced suspicions

No additional defect is asserted. A wrong request being adopted through an
ordinary, unmodified approval history was not reproduced. The direct-rewrite
metadata experiments above do not establish that. Machine power loss and storage
durability beyond process exit/injected failures were not tested.

5. Tests the sandbox stopped

None. All main, baseline, race, actual-process-exit and selected prior regression
tests ran. No WinError 5 or ACL bypass was needed. The inherited-ACL temp fixtures
were selected from the outset, as in the earlier reviews.
