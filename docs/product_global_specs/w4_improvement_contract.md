# Between-round improvement (W4c)

`g6.harness.improvement` drafts a candidate profile for the coding review, runs the
existing held-out gate on it, and records what a person did on the existing approval
surface. It is draft-only (owner ruling, 2026-12-05): it never moves a profile head,
never edits G6, a check or the person's code, never opens a dialog and never passes a
person's name. It adds no CLI command, MCP tool, REST path, approval surface, error
code or model call of its own. At most four tuning rounds are ever opened.

## What a person does, and what this module does

1. The person declares one workflow under the name `improvement.WORKFLOW`
   (`g6-review-improvement`) in the Python file `G6_METAHARNESS` names:
   `WORKFLOWS = {improvement.WORKFLOW: improvement.review_workflow(cases, dev=..., held_out=..., optional_tests=...)}`,
   and confirms it in the client's dialog (`metaharness_confirm`). Nothing here enrols it.
2. Between rounds, `improvement.propose(round_id, profile_delta, origin)` drafts a
   candidate and `improvement.gate(proposal_digest)` evaluates and decides it. Stop's
   closing observation calls both when the confirmed workflow is draft-ready and the
   existing learning, record, monitor, stop and allowance checks permit it.
3. The person approves in the client's dialog (`metaharness_approve`). That existing
   surface writes the bound receipt and activates; this module does neither.
4. `improvement.approve(decision_digest)` and `improvement.activate(decision_digest)`
   validate and record what the person did. `improvement.monitor()` runs the existing
   monitor and records it; `improvement.rollback()` records a rollback the person made
   (`metaharness_rollback`).

`session_frame.observe` calls `improvement.check(frame)` after the prompt hook's
`before` snapshot and after Stop's `after` snapshot,
and `session_frame.reviewing("mcp")` calls it when a bound MCP review ends. A direct
`Frame.snapshot` call does not. It reads what G6 recorded under its own state folder,
loads no workflow code, never fails its caller, and writes `improvement_checked`,
also when the protected monitor is off. With the record off nothing is written.

After Stop's check, the draft rule adds declared optional checks not yet selected.
When all are selected, it can append one fixed reminder to check every stated
requirement; it never copies session prose into a prompt. The round identity binds
the session, task and newest recorded review/state event (the run when neither
exists). A round already opened by this rule is not drafted again. The existing
gate runs the confirmed workflow, including its declared review executor and model
when configured; tests use fake review execution. No dialog or activation runs.

## Standing (`improvement_checked`)

| status | reason | when |
|---|---|---|
| `paused` | `none` | `G6_SELF_IMPROVEMENT=off` |
| `not_enrolled` | `none` | no workspace for the workflow under G6's state folder |
| `draft_only` | `unregistered` | a workspace with no confirmation G6 recorded |
| `stopped` | `none` | the stop switch is engaged |
| `stopped` | `protected` | protected drift was recorded, now or in an earlier session |
| `stopped` | `budget` | an activation past the limits was seen, or all four rounds are used |
| `stopped` | `unknown` | the improvement state chain cannot be read |
| `draft_only` | `no_round_bound` | the round bound is below one |
| `paused` | `protected` | the session's learning hold |
| `waiting_person` | `no_approval` | a recommended candidate has no recorded activation |
| `draft_only` | `no_approval` | otherwise |

`eligible` is never written: no state lets this module act without a person.

## Proposals

`profile_delta` may set `prompt` (text only), `pipeline` (tool order) and
`extra_checks` (optional check selection). Any other profile field, and any `files`
entry the session's protected union (`Frame.tool_inventory()`: the complete
`merge_evidence_gate.protected_set()` plus attachments) protects, is recorded as
`candidate_proposed` with status `rejected_protected`; nothing is proposed. A union
that is not complete protects every file. A `files` entry outside the union is
refused without an event: a source change is owner maintenance, never a learning
candidate. An accepted delta goes to `MetaHarness.candidate`; its schema refusals stand.

The round's failure summaries come through a narrow seam, `round_summaries(round_id,
reader=None)`. The default reader is `g6.harness.review_memory.round_summary` (W3b).
Where that module is absent or fails, the answer is "not available" and proposing
continues without it. At most 50 summaries are read; only their digest is recorded.

## The gate runs the real review

`ReviewFactory` is an `ExecutorFactory` whose every case is one
`patch_review.review_patch` call through the recorded profile: `extra_checks` selects
optional test groups, `prompt` goes in front of the review's instructions to the model
the review asks (only when the workflow declares one and `propose=True`), and
`pipeline` steps run on the reply in order. Each case's stated requirements and their
checks are always sent; a profile has no field that removes them. `gate` refuses, before
anything runs, a workflow whose executor is not `ReviewFactory`, and a session whose
protected set cannot be attested. Every review run draws on one
`SharedBudget(IMPROVEMENT, scope="improvement")`; a refused run makes the result
`block` / `resource` and `partial`. `candidate_gated` follows `evaluate` and `decide`.
A gate refusal says nothing about any coding patch.

## Approval and activation are records

`approve` takes no actor. It answers `invalid` for a decision this module did not
gate, a verdict other than `recommend`, a partial evaluation, a decision whose
workflow, base or judging code changed, a receipt that does not match its own digest
or the decision, an automated or empty name, the proposer's own name, and a receipt
already used. No receipt is `missing` (`waiting_person`). Only the existing
`client_consent` receipt of a person gives `approved`. No name enters an event.
Stop, budget and protected or learning holds also hold approval: no approval row or
`candidate_approval` is written, and the receipt remains usable after the hold lifts.
After releasing the harness operation lock, approval re-reads state under the state
write lock and re-checks holds, receipt use, and the current file-backed harness head
and versions. It never takes the harness operation lock while holding the state lock.
The store is reloaded again after the recorded-version read. A changed store head requires a fresh
snapshot (at most three attempts); corruption or continued movement returns `blocked` / `unknown`
with `G6_E_WORKFLOW_RECORD_UNREADABLE`, publishes no approval and releases the state mutex.
Its event and approval row are written
under that same lock, so concurrent callers record one approval and one used receipt
(`invalid`) outcome.
An approved event's occurrence is keyed by the receipt digest. Under the state lock,
a global receipt journal locates its project and request across runs and projects.
A completed entry is only a locator: approval reads the named ledger event and
checks its project, task, run, sequence and receipt digest before returning duplicate.
Unreadable history or a mismatched reference returns `blocked` with
`G6_E_WORKFLOW_RECORD_UNREADABLE`, appends no approval row and consumes no receipt.
A pending entry is settled from its project's ledger: an existing approved event
completes it, an unknown or unreadable destination stays pending and refuses with
`G6_E_WORKFLOW_RECORD_UNREADABLE`, and only a destination whose folders are listed
successfully in one scan, remain readable directories with unchanged identities and types
when re-statted after that scan, and hold no approved event is voided and atomically replaced
with the current caller's destination before any new event write.
The strict absence check (successful parent listing plus lstat) is confined to approval settlement and
failed-approval withdrawal scans;
ordinary workflow store and session operations retain their existing absence and error behavior except for the
ordinary reservation withdrawal rule below.
Within settlement, a file seen present and later missing is an unknown concurrent change, never empty history;
approval refuses without changing the pending journal or consuming its receipt, and releases its mutex for retry.
The raw record writer validates an explicitly supplied approval receipt as a non-empty SHA-256 string before
any store access, using the typed writer's `field_type` refusal for invalid values. At the record layer, one
approved event is allowed per (project, receipt), with the project taken from the record. Its receipt locator
retains each project's pending or completed binding; an unreadable locator or destination refuses as unknown.
Each binding, and each session/run hint, is kept for the storage policy's locators period (workflow-storage.v7:
180 days from its own last write) and goes with deletion of the run, task or project it names; after that, the
improvement store's own approval rows still refuse a receipt used before.
An identical approval event retried after a crash returns `False` without changing the record or locator;
the same event id with different bytes refuses with `G6_E_WORKFLOW_EVENT_ID_CONFLICT`. A different event for
the same (project, receipt) still refuses with `G6_E_WORKFLOW_APPROVAL_EXISTS`. After a typed approval fails,
its sequence and accounting reservation is withdrawn only when a checked, readable run under the session
writer gate proves that its canonical event body is absent. A same-id event with different bytes is a conflict,
not evidence that this writer's event was stored. A clean refusal, including a busy or failed receipt lock,
leaves the exact prior session bytes untouched, including the bound current task. The proposal is computed in
memory, so a checked refusal performs no session write. A stored event, an off record, or any unknown read
retains the proposed position and reports `missing` / `record_unreadable` when the append outcome is uncertain.

Sessions use `<session>.state.json`, a `workflow_session_state_v1` JSON document with integer `version: 1`,
`index` (the five `workflow_session_v1` fields, including `next_seq` and `current_task`) and `accounting`
(the `workflow_session_usage_v1` counters and run identities). Under the session writer gate, publication writes
a temp beside this file, flushes and fsyncs it, performs exactly one `os.replace` onto the state file, then fsyncs
the directory where supported. Only the replace publishes state. A cut leaves the exact old or new document;
an unpublished temp is never read as state. Ordinary failures remove the temp. There is no aside, restore marker,
intent journal or rollback stage.

If no state file exists, the legacy `<session>.json` and `<session>.usage.json` pair retains its existing decoding
rules. The first successful write publishes the single state file, then removes the legacy pair last. A present
state file is always authoritative, including when legacy removal was interrupted; a valid open retries that
cleanup. Readers never combine representations or fall back from a damaged state file. Damage is unknown for
that session alone, with `G6_E_WORKFLOW_RECORD_UNREADABLE` (`missing` / `record_unreadable` for typed writes).
An existing session keeps its original expiry-sweep file timestamp unchanged through migration, scrub, rewrite,
withdrawal and publication; only a brand-new session starts a clock.
Task/run deletion, expiry and project deletion remove the state file and any legacy peers. Whole-session removal
deletes obsolete legacy peers before the state file, so a blocked peer cannot expose an older pair after partial
deletion. Removal never restores deleted bytes. No leftover temp or obsolete journal can rewind a session or undo
partial deletion. Before every ledger append taking a session position, the record writer ensures a session/run
locator hint is written, including approved, declined, missing and invalid approvals. These hints carry no event authority:
malformed, foreign or unrelated hints cannot establish a position, and a chain without a matching session event
supplies no evidence. An unreadable hint or failed hint-directory listing is unknown with
`G6_E_WORKFLOW_RECORD_UNREADABLE` (`missing` / `record_unreadable` for typed writes): the next writer takes no
position, appends nothing and publishes no state. Only lstat ENOENT/ENOTDIR proves a hint name or directory absent;
links and non-regular names are unknown. Identical hint bytes require no replacement. A refused hint write before
the ledger append withdraws only its own ordinary reservation from current state, leaving no sequence gap.
The same absence rule applies to hinted chains, session state and task/run inventories: only explicit lstat
ENOENT/ENOTDIR establishes absence. Access and sharing errors are unknown, never empty history or missing state.
A typed writer encountering them returns `missing` / `record_unreadable` before taking a position, appending or
publishing; after readability returns, checked ledger events still establish the next position. Optional removal
of obsolete legacy peers cannot replace or invalidate the already readable published state; strict deletion
cleanup remains unfinished when a peer cannot be stated or removed.
An approval
may reach the ledger before state publication; a later typed writer advances from checked approval events in
its held run set, never from recovery files. A reader blocking publication on Windows leaves the old state whole
and reports unknown; the ledger event preserves the approval for a later writer.
For ordinary reservation withdrawal, only `os.lstat` of the run chain itself returning ENOENT or ENOTDIR proves
absence of that name. A dangling link, any link or non-regular chain, or a failed `os.stat` after a positive lstat
is unknown with `G6_E_WORKFLOW_RECORD_UNREADABLE`; its position is retained. Withdrawal reads the current state
under the session writer gate, subtracts only its own reservation and accounting charge, and preserves later
bindings, closure and other writers' positions. A later higher position is never renumbered; its gap remains.
The append and withdrawal session-name probes also use explicit lstat: only ENOENT/ENOTDIR means absent;
access/sharing errors and links or non-regular names are unknown, retain the position and publish nothing.
If a removed current task needs replacement, prior accounting may locate a retained run, but only its
checked matching session events establish a replacement task; old counters and run inventories are never restored.
Another task's unlistable runs inventory is named in a warning and does not block task/run deletion. A retained-event
scan that skips such an inventory cannot authorize session removal: the session is kept with the deleted bindings
scrubbed. If no replacement task is known, its required current-task field uses an all-zero hex placeholder
(all-f when deleting the all-zero id); neither placeholder counts as a session task binding in either deletion door.
Task/run id folding admits ASCII only; non-ASCII spellings cannot alias a valid id or its receipt identity.
Task/run deletion cannot certify completion while a damaged session state could still own references to that
scope. It returns the existing `incomplete` result and `deletion_unfinished` receipt reason until repair permits
checked cleanup, including a retry after the scope files are already gone. Damage checks reuse each deletion
pass's listing, retaining the three-pass bound and all removal progress. Whole-project deletion can remove damaged
state without decoding it.
Invalid receipts refused during event construction also carry `field_type`, before any store access.
A closed original session cannot strand an unused receipt or block another project's approval. A crash after
the event but before its approval row reuses that event on retry. A missing or off
typed write returns `blocked`, appends no approval row and leaves the receipt usable.
Here, invalid forged receipts means malformed or mismatched receipts. A same-user
process can write a correctly bound `client_consent` receipt directly, without the
dialog; that receipt is accepted as a person's approval. Same-process imitation is
outside this approval check's guarantees.

`activate` records `candidate_activated` only when the approval is recorded, the
store's head is that person's activation of exactly this decision and candidate, a
`pre_activation` protected snapshot is stored without drift, and the limits have room.
It is provisional and names the previous approved version and its profile digest.
A duplicate of the same activation is checked on rows read under the count lock,
before testing the limits, and never becomes unauthorized. Its missing event is
completed under that lock on retry, using a stable occurrence and its original
record attribution, even after a crash following the event but before its marker.

## Limits, durable across restarts

At most 3 proposal attempts per round and per 24 hours, 1 recorded activation per
round and per 24 hours, and 4 rounds. Counts live in a hash chain under G6's state
folder, with a separately retained head checked through `ChainLedger(expect_head=...)`.
Reads and writes share an OS lock; every completed append keeps its head before the
work it counts. A cut tail, missing checkpoint or unreadable chain fails closed.
Existing unanchored state requires owner maintenance; it is never silently trusted
or reset. A clock that moved back
counts as inside the window. A fifth round is refused. An activation past the limits
is recorded as unauthorized, gets no `candidate_activated`, and stops improvement.

## Monitor and rollback

`monitor()` calls the existing `MetaHarness.monitor` only for an activation recorded
here that the head still stands for, and writes `candidate_monitored` with the newest
protected snapshot event. The existing monitor's demotion is recorded as
`candidate_rollback` (`measured_drift`): `complete` only when the head stands for
exactly the previous approved version and profile; history is kept by the store.
Recorded protected drift writes `candidate_rollback` (`protected_breach`) naming the
last approved version, once, and stops improvement. No checker byte is edited.
The stop is rechecked under the state lock before pinning. If an activation's event
was lost in a crash, a person's rollback uses that activation's own recorded approval
event, or its gate event, as its trigger. A missing typed write records no completed
rollback and returns `blocked`, allowing a later retry; `rolled_back` requires a
stored typed record.

## Stated limits

The 2026-12-10 repair keeps unknown distinct from absent without letting housekeeping
replace the person's main answer. Deletion with an unreadable task inventory, bound
chain, session inventory or inspection file returns `incomplete`, with the full
reliability envelope and `G6_E_WORKFLOW_RECORD_UNREADABLE`. Only explicit
ENOENT/ENOTDIR for a name establishes absence. Session and expiry inventories use
explicit directory listing; a listing failure cannot establish an empty inventory.

Expiry is best effort: `unknown` counts skipped parts and `warnings` gives fixed
diagnostics. It continues with independently readable sessions, decisions, feedback
and exports. An unknown session-name metadata probe prevents all removals in that pass.
A bad decisions/feedback file does not stop later files. Export and
correction keep their own result; expiry warnings are reported as housekeeping.
An unstatable corrections file remains incomplete and is never overwritten.
Expiry and deletion refuse non-plain receipt destinations and temporary names before
writing, keep their bytes, and name the receipts part in a fixed warning. A readable
receipt with no due rows and no other expiry work remains an exactly quiet no-op.

A named store link with an explicitly absent target stops improvement as unknown,
with `G6_E_IMPROVEMENT_STORE_LINK_BROKEN` and a recovery step, while still recording
`improvement_checked` with reason `unknown`. Unreadable improvement history or a
dangling history link also stops with unknown counts; no counter is reset.

The store-link code, `why` and `next_step` are internal-only diagnostics returned by
the Python `improvement.check()` call. `session_frame._improvement_checked()` discards
that return value; the recorded standing includes `stopped` / `unknown`, but these
diagnostics do not reach the person's hook or MCP reply.

Source capture skips a positively identified dangling link as contentless. Its
`SourceCapture.not_captured` inventory lists the repository-relative name and
`dangling link, not captured`; mapping entries keep identities over the remaining
sources. Unknown metadata for the link itself still withholds the affected identity.

- Without an existing bound receipt, a headless session records `draft_only` or
  `waiting_person` and nothing is activated. A same-user process's correctly bound
  receipt is accepted even without the dialog, as stated above.
- The activation limits are recorded, not enforced: the existing surface activates on
  the person's approval before this module sees it. Enforcing them needs one call in
  `metaharness/surface.py`, which this part does not change.
- After protected drift the record is `partial` while a provisional version is still
  the head: the person moves the head back in the client's dialog.
- Nothing here clears a `stopped` standing; that is owner maintenance of the state chain.
- `Frame.close()` has no hook caller at this base, so Stop's closing snapshot stands
  in for session close.
- Only draft proposal and gating are wired to Stop. `approve`, `activate`, `monitor`
  and `rollback` remain reachable through the existing Python surface and have no
  new hook, CLI, MCP or REST entry. A person must use the existing approval/activation
  surface, then call the Python recording functions. Round summaries are read by
  `propose`; the drafting rule does not generate a prompt from them.
- If an append's checkpoint replacement itself is interrupted, its head mismatch
  stops improvement for owner maintenance rather than reopening a count.
- The gate can decline a useful candidate on small evidence.
- One gate has the shared improvement ceilings (600 seconds, 200 review runs, base and
  candidate both counted); a suite that needs more ends `block` / `resource`.
- A protected or certificate-bound change is owner maintenance with issuance, never a
  learning candidate.
- No model weight is trained here (requirement J1) by construction, not by measurement.
- Nothing here promises that a profile keeps improving.
- At this base, on Windows, the existing activation in a workspace under the G6 home
  fails while copying the home (the workspace's held lock file cannot be read). This
  module requires that default workspace, so on Windows steps 3 and 4 wait on that fix.
