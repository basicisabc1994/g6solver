# Typed workflow events

The record's additive writer is `g6.harness.workflow.typed_writer.append_typed`. It records supplied facts; it
does not observe hooks, execute checks, call models, read referenced artifacts or change a review result.
The existing `workflow.event.v1` envelope, event identities and run hash chains remain in use. Historical events
retain their existing validation. Existing read and export paths preserve typed events too.

`typed_schema.REGISTRY` is the single executable field catalogue: 64 closed kinds. `validate(kind, data)` returns
an empty tuple or one of `unknown_kind`, `data_type`, `item_limit`, `unknown_key`, `required_key`, `field_type`.
It returns no offending value. These kinds are registered:

| Owning table | Kinds |
|---|---|
| Execution | requirement_bound, source_checked, template_decision, custody_saved, check_recorded, authority_decision, step_link, repair_transition |
| Intent and control | self_view, requirement_inventory, intent_requirement, plan_risk, competence_assessed, mode_selected, confidence_assessed, claim_fingerprint, overclaim_observed, control_decision, check_observed, question_dispatched, question_dispatch_cancelled, question_received, answer_checkpoint |
| Retained learning | failure_captured, memory_retrieved, memory_reused, knowledge_version, consolidation_finished, competence_tally, routing_policy, memory_manifest, memory_cost, memory_removed |
| Protection and activation | protected_snapshot, protected_tool, protected_breach, improvement_checked, candidate_proposed, candidate_gated, candidate_approval, candidate_activated, candidate_monitored, candidate_rollback, state_bound |
| Record | session_open, hook_observed, turn_open, edit_observed, turn_close, entry_started, entry_finished, review_invoked, request_observed, budget_snapshot, signal_calibration, limit_reached, terminal_assessed, claim_traced, score_dimension, composition_selected, loop_observed, session_close, disclosure_observed, event_schema_audit |

The registry lists every kind's exact extra fields and literal sets; the independent test fixture pins all five
tables. No behaviour of the owning packages is installed by registering their kinds.

`question_dispatch_cancelled` corrects a pre-send dispatch with reason `decision_unrecorded` or
`worker_not_started`; neither cancellation represents a transport send.

| Type | Accepted value |
|---|---|
| H | 64 lowercase hexadecimal characters |
| U | Integer from 0 through 2^53-1; bool refused |
| N | Integer 0..2^53-1, or finite float 0..9007199254740991 (`MAX_N_FLOAT`); bool and negative zero refused |
| P | Finite float from 0 through 1; integers, bool and negative zero refused |
| B | Bool |
| E[...] | Exactly one listed string literal |
| H[] | At most 50 digests |
| ? | Optional; omit the field, with its name recorded in envelope `missing`; null is refused |

Every new event has `w_version:1`, `session_id:H`, `seq:U`, `phase:E[precoding,repair,sentinel,unknown]`, plus
optional `invocation_id:H` and `elapsed_ms:U`. The writer supplies version and sequence. Callers provide session,
phase and the kind's extra data, with invocation and elapsed time as separate arguments. Unknown fields, free
strings, paths, nested objects, nonfinite values and more than 50 keys, refs or list items are refused. The writer
does not truncate lists. The two registered `source` fields admit only their table's literals; historical text
field restrictions stay in effect. New Ref kinds are `process_artifact`, `inventory`, `manifest`, `calibration`,
`memory_entry`, `candidate`; each id is a digest. The typed path also requires digest ids on older Ref kinds.
A Ref grants neither a read nor disclosure.
The Event itself enforces these rules for any registered kind carrying `w_version`: exactly integer 1,
closed data, no `observed`, only that kind's optional names and writer incomplete codes in `missing`, and digest
reference ids. The record's numeric rules still apply to every number; a version key cannot lift the integer cap.
Typed `sources` is exactly the one-element tuple `(workflow_source(project),)`: `workflow:<project digest>`.
No other source, duplicate source or free name is accepted. Typed `at` has exactly the canonical UTC spelling
`%Y-%m-%dT%H:%M:%SZ`, including when an Event is constructed directly. The other envelope fields stay closed:
project, task and event id are digests; run is 32 lowercase hex digits; provenance is one of the existing five
literals; baseline and artifact digests are empty or H; refs are at most 50 known kinds with H ids and H digests;
observed is empty; missing uses only the kind's optional names and its allowed incomplete codes. The envelope
schema is still exactly `workflow.event.v1`, and the kind and data must pass the registry together.
Events without `w_version` keep their historical rules. A search of the release base 1744ed40 found no event
carrying that key.
Years 0001 through 9999 are supported. Canonical time is formatted from numeric components with four year digits,
without relying on the platform C library's year padding. Non-text caller times are `envelope_invalid`.

`WriteResult` has `status` (`written`, `duplicate`, `missing`, `off`), `event_id`, `occurrence_id`, `seq` and
`missing` (closed codes). Optional absence names live in the stored envelope; the result includes them for a
written or duplicate event. The writer catches validation, lock, decoder and storage exceptions. It takes no
caller's result to modify. A failed reservation or append returns missing; an append that failed after reservation
does not reuse the position. Host interruption and process termination retain normal host semantics.
`written` means the record append returned True. The target run must already exist under this task, checked
before write admission or session creation; its chain must contain a run before any position is reserved.
A False append is `append_failed`, never `written`.
Caller `at` must equal its own parse-and-render in the record's UTC format (`%Y-%m-%dT%H:%M:%SZ`) and be no later
than the writer's clock plus 60 seconds for a new occurrence; noncanonical, empty and further-future new values
are `envelope_invalid`. A caller's `at` in the past is accepted. It does not
change how long the session's files are kept: that runs from the write (storage policy). Retry lookup precedes that bound: a matching stored time remains a duplicate even after
the writer's clock has moved backwards. A changed supplied time is `retry_mismatch`.

Omit `occurrence_id` to mint a new host occurrence. Save the returned digest and pass it on retry: a retry finds
the existing id before reserving another position. Identical calls without that id are separate occurrences.
`retry_of_event:H?` is accepted only in `entry_started`, the table that declares it. Retry callers must keep the
original session, run, kind and occurrence id. Before reservation the target chain is checked for that id:
another session's or historical event returns `event_id_conflict`; this session's equal event is `duplicate`.
Changed data or caller-supplied envelope fields return `retry_mismatch` without overwrite or reservation. Within
data, only `seq` is ignored. Writer-derived envelope `missing` names are ignored; when `at` is omitted, its
writer-generated value is ignored too. A close preserves the caller's supplied completeness flags for exact retry
identity. Writer-derived `sequence_gap`, `count_mismatch` or `storage_limit` makes the close incomplete regardless
of those flags. Retry the original call; changing either supplied flag returns `retry_mismatch`.
Comparison uses the canonical JSON bytes that would be stored: an integer 1 and a float 1.0 differ.
A matching retried close beside a damaged index returns `session_invalid` if its index cannot be closed again;
the stored close is unchanged. A busy run lock is `lock_failed` at both lookup and append; damage remains
`record_unreadable`. A position reserved before a busy append remains a gap.

Digest preimages are explicit where this writer makes them:

- An occurrence is `digest(["workflow.occurrence", uuid4_hex])`.
- An event id is the existing `digest(["workflow.event", run, kind, occurrence_id])`.
- A storage meter id is `digest(["workflow.storage", session_id])`. The writer's budget native id is
  `"workflow.storage_budget:" + session_id`; the marker native id is `"workflow.storage_limit:" + session_id`.
  These contain a prefix and cannot be supplied through the caller's digest-only occurrence argument, including
  by another session. The former budget/marker occurrences `digest([session_id, "storage_budget"])` and
  `digest([session_id, "storage_limit"])` are also reserved: caller attempts return `reserved_event_id`.
- `digest` hashes UTF-8 bytes of strict JSON, sorted keys, compact separators, using the existing ledger function.
  The existing chain hashes canonical event bodies and links entries with their existing hash rules.
- Caller-supplied `*_event` fields name event ids. Caller-supplied `*_sha256` fields name exact artifact bytes
  (`sha256`) or canonical structured data (`digest`). Their producer must document the preimage and serialization
  in its artifact contract. This stage does not guess those bytes, authenticate them or open them.

A digest names bytes. It is no evidence of content quality, execution, correctness, approval or delivery.
A digest field carries 32 bytes of the caller's choice. It is no barrier against a caller encoding content as
a digest, including hex-encoded text. The trust boundary is that callers are G6's own packages.
Next-stage caller note: `check_observed.hypothesis` remains H; this stage installs no diagnose-to-record caller wiring.
Cost: a caller holding a shorter hypothesis id must pass the SHA-256 of that id's UTF-8 bytes.

The sequence index is `ProjectRecord.root/sessions/<session_id>.json`. Its only fields are
`schema:workflow_session_v1`, `session_id`, `next_seq`, `current_task`, `closed`. Existing artifact/loop locks
precede the session writer gate, then the short sequence lock. Under that lock the existing whole-file writer
flushes and syncs the increment before append. The sequence lock is released before the existing run-chain writer
locks the chain. No model work occurs under a lock. The writer gate serialises concurrent typed writers across
runs and tasks, including bounds accounting. Sequence gaps remain visible. A close with gaps, a storage limit or
inconsistent declared event/entry/turn counts is stored with closed missing codes that override completeness flags.
`event_count` includes the closing event; turn and entry counts count `turn_open` and `entry_started` events.
Closing the index prevents later fresh events; retries still return the stored event.
The scan counts only registered, valid version-1 events; old-style and invalid entries do not count as typed facts.

Beside the index, `sessions/<session_id>.usage.json` holds exactly `schema:workflow_session_usage_v1`, `session_id`,
`event_count`, `new_bytes`, and `runs`. Counters are U integers. Each run identity is `[task_digest, run_integer]`;
the existing 32-hex run id is encoded losslessly as an integer 0..2^128-1, rendered with 32 hex digits on read.
The list contains no duplicate identities and at most 20,000 pairs. The decoder refuses bodies above 4 MiB.
Under the writer gate, the existing whole-file helper syncs accounting before the index increment and append.
It charges each attempted new event and its bytes before append, so a crash can overstate usage, never understate.
It also charges 16 extra bytes per event to cover growth of the chain position if another session writes between
the scan and append. `reserve_sequence(record, session_id, task)` acquires the writer gate and charges one reserved
position without an event, preserving bytes and touched runs. With `accounting=body`, the caller holds the gate;
the body must be valid and cover the next position. Both forms sync accounting before the index.
The bare form raises `SessionRefused("storage_limit")` at the ordinary event or byte bound, before either write;
it cannot consume the positions reserved for markers and the close. The typed writer supplies accounting for those.
If the index is ahead of accounting (including missing
accounting), the writer conservatively charges those positions as reservations without events. It never reuses
them; later facts and an incomplete close can follow. No missing event bytes are invented or unrelated runs read.
If a crash leaves accounting before the first index write, orphan accounting ages from its own mtime.
An append reads each listed run and the target at most once beyond the existing record append's own read; it
never scans unrelated tasks. Accounting has exactly the index's lifetime and is removed with it. Cleanup skips an
accounting path already removed with its index; successful task deletion reports `deleted`, failed removal `incomplete`.
Run and task deletion scrub readable session files naming the scope; unreadable files and parts are left exactly
as they are and never admit a target or fail deletion. An unrelated readable file is not rewritten or locked beyond
its read. A matching file that cannot be changed leaves deletion incomplete.
A busy gate permits only a read-only observation to identify an unfinished target; changes require the gate,
then index lock and a fresh read. Unrelated or unreadable files still do not make deletion unfinished.
A deleted current task is replaced from remaining accounting pairs, lexically first, else from retained typed events
of that session; with neither,
the readable pair goes whole. Counters and issued positions remain conservative. Parts are checked independently.
Expiry is a separate whole-pair step: it uses the retained-event scan and index/representative mtime, saves bytes for
rollback, and never needs accounting or parts to parse. A rollback and a deletion's scrub give each file back the
time it had. A pair with a file that is not a plain file is left as it is by expiry. An orphan accounting part has the index's lifetime too.
Preserving rewrites stage a distinct opaque-id `.json.part` beside the pair; a stopped stage remains discoverable
by session expiry, and a normal return removes it without overwriting an unreadable existing part.

Deletion drops exports before stripping entries or removing the scope's own files. After removing those files it
lists sessions, taking one writer gate then index lock at a time. It lists again until a pass finds no readable
reference, at most three passes; otherwise incomplete. It never freezes every gate.
Task and run deletion drops exports again after the sessions step, before the final receipt. Project deletion also removes
its own files before taking each known session gate to remove that pair, and finally removes session sidecars.
The project-wide retained-event scan is lazy, once, only for affected sessions without remaining accounting tasks.
A failed scan makes only those sessions unfinished; the message says another part of the record cannot be read.
The writer checks the reserved run still exists after reservation while holding its gate. If absent, it withdraws
its reservation and returns the existing envelope_invalid code (also for a deleted project). A file that was not
there before the reservation is not there after the withdrawal. A writer that checks
before removal has its files on disk when deletion lists; one checking after removal takes them back. Together
these leave no readable session reference to the deleted run, without a freeze of all gates.

An unfinished deletion reports its actual removal count and unfinished steps, with ask-again words in corrections
and the MCP next step too. A readable session-only reference remains a target, including a stale part. Only a deletion's own deletion_unfinished line admits its retry; a completed line admits nothing.
A retry admitted only by its line keeps a later export only if no entry of `tasks[]` has `task == ident` for a task
scope, or no entry of any task's `runs[]` has `run == ident` for a run scope. An export written no later than that
unfinished line, an export that cannot be read or parsed, or an export for any other scope
(project) is dropped. The retry completes with the earlier count plus any export files removed.
With no project folder, refusal creates nothing, locks included; with an existing
folder it writes no record data. A started deletion leaves deletion_unfinished and merges only into that unfinished
line on retry. Completion changes it to deletion_requested with the accumulated count and completion time; completed
lines are never merged into later deletions. A successful second final receipt write means deleted. Receipt counts must be integers, never bool; a line that is not a receipt is dropped at the next
write and the other lines are kept. Expiry takes the deletion receipt lock before it removes anything and holds
it to its receipt; while the lock is busy it removes nothing, and it never raises a lock or file error. Busy chain locks and failed rewrites never authorise whole-file removal;
only a chain read and found unreadable goes whole. A rewrite that keeps some entries and stopped part-way reads
as before or as after, never as unreadable. An unopenable run lock is record_unreadable; a timed-out opened
lock is lock_failed. Removal and pruning decide from lstat and unlink links/reparse points without following them.
The reply counts this request. The storage policy is workflow-storage.v7.

A task/run deletion cannot scrub a session file G6 cannot read.
Cost: any task/run id inside it stays until that file goes at expiry or with the project.
Expiry does not scrub expired task/run ids from retained session accounting.
Cost: the ids last as long as that session's files.
If both final receipt writes fail, or the G6 process ends during a deletion, or a rewrite of a
kept file stops between its two moves, the line stays deletion_unfinished and asking again completes it.
Cost: some or all of what that request removed is not counted, so the completed count can be lower than what
was removed.

Bounds are 20,000 new events and 8 MiB of new bytes per session across runs and tasks. Byte accounting includes
the complete existing JSON ledger lines and LF separators for new session events, including envelope and chain
fields. Historical events do not consume the new allowance. The last 100 events and 64 KiB are reserved for
limit/end/missing markers. External limit markers may use part of that reserve; three positions and half the byte
reserve remain for a storage budget anchor, storage marker and close. Ordinary facts stop at the ordinary bound.
Once the writer's storage marker exists, ordinary facts remain refused even if a smaller fact would fit; only
reserve limit markers and the close may follow. Retries of already stored facts still return duplicate.
One `limit_reached` records omitted facts with `storage_limit`, and a later close stays incomplete. When no budget
anchor exists, the writer records an incomplete `budget_snapshot` with `execution_meter_unavailable`: its zero
execution fields are missing placeholders, not measured zero usage or execution caps. Writer markers have
`host_observed` provenance and the writer's current time, empty baseline/artifact digests,
no refs, invocation id or elapsed time from the refused call. Their session, phase and identities locate the limit.
With several recorded budget snapshots, the storage marker names the greatest session `seq`; an event-id lexical
tie-break makes the selection deterministic even for direct helper calls. Run enumeration order has no effect.
Storage enforcement uses only the event/byte limits above. No settlements are merged into invented aggregates: an omitted settlement is
missing. `storage_limit` is returned only after its marker exists. If the reserve itself cannot fit the marker,
the result is `append_failed`; disk and lock failures likewise retain their failure codes.

`G6_WORKFLOW_RECORD=off` keeps the existing off meaning: no directory, index, lock or event is created by this
writer; the result contains `G6_E_WORKFLOW_RECORD_OFF`. Collection does not affect reading old events.
Session files follow the adjacent [storage policy](workflow_storage_policy.md), including shared-task deletion.
Closed result codes are: `unknown_kind`, `data_type`, `item_limit`, `unknown_key`, `required_key`, `field_type`,
`G6_E_WORKFLOW_RECORD_OFF`, `envelope_invalid`, `session_invalid`, `session_closed`, `sequence_exhausted`,
`lock_failed`, `append_failed`, `record_unreadable`, `internal_error`, `storage_limit`, `sequence_gap`,
`count_mismatch`, `execution_meter_unavailable`, `retry_mismatch`, `event_id_conflict`, `reserved_event_id`.
Written/duplicate results may also name absent optional fields from that kind's registry.

This record cannot show unobserved work, recover the preimage of an actual cryptographic hash, establish artifact
authenticity, supply absent token meters, or establish check quality or oracle truth. Complete inventories also
need trustworthy external observations; matching recorded counts alone cannot establish that observation coverage.
Session lock files may remain until project deletion. The static writer inventory checks for an admission call
in a function; it does not establish that call's order relative to writes.

V-7: The byte bound binds first; the smallest events stop a session near 7,000, so 20,000 is an unreachable ceiling.
Cost: callers cannot plan for 20,000 stored events even with minimal facts.

V-9: A damaged run anywhere in the project prevents expiry from removing session files whose references are unknown.
Cost: expired indexes and accounting may remain until the damaged run is explicitly removed.

V-10: A damaged run once touched by a session stops later typed writes for that session, including in another task.
Cost: the caller receives `record_unreadable` until that listed run is removed; deletion scrubs its touched identity.

V-11: Sessions racing for one event id can both pass lookup; the loser reserves a position and gets `append_failed`.
Cost: the losing session has a gap, rather than a pre-reservation `event_id_conflict`; nothing is reported written.

V-15: Task/run deletion leaves unreadable session files untouched; expiry uses their representative age without parsing.
A session file that is not a plain file is left by expiry too.
Cost: an id in an unreadable file survives task/run deletion until session expiry or project deletion.

V-16: A valid typed event appended outside `append_typed` with an unissued position makes that session invalid.
Cost: every G6 package must use `append_typed`; later calls otherwise return `session_invalid`.

V-14: The kind table is add-only: later changes may add kinds, optional fields and literals, never withdraw or tighten one.
Cost: stored events are checked on read, so tightening the table can make existing runs unreadable.

Measured cost: each append re-reads its run file; the second review measured about 1 second at 5,000 events.
Cost: concurrent writers of one session can time out on the 5-second lock from about that size.

Measured contention in review 3: at about 25,000 entries in one run, 7 of 21 concurrent appends were refused; none at 6,000.
Cost: busy run locks return `lock_failed`; an append already reserved leaves a gap and needs a later occurrence.

Callers must keep a session's typed events far below the bound until a later change removes the per-append re-read.
The release-base reader can refuse this branch's new `source` fields and new Ref kinds; older copies cannot be
assumed to read these runs. A power loss after a rename not synced to the directory can still leave an index behind
its chain (`session_invalid`); this stage does not heal unissued positions. A second worktree has its own sequence.
