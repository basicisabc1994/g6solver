# Typed workflow events

The record's additive writer is `g6.harness.workflow.typed_writer.append_typed`. It records supplied facts; it
does not observe hooks, execute checks, call models, read referenced artifacts or change a review result.
The existing `workflow.event.v1` envelope, event identities and run hash chains remain in use. Historical events
retain their existing validation. Existing read and export paths preserve typed events too.

`typed_schema.REGISTRY` is the single executable field catalogue: 62 closed kinds. `validate(kind, data)` returns
an empty tuple or one of `unknown_kind`, `data_type`, `item_limit`, `unknown_key`, `required_key`, `field_type`.
It returns no offending value. These kinds are registered:

| Owning table | Kinds |
|---|---|
| Execution | requirement_bound, source_checked, template_decision, custody_saved, check_recorded, authority_decision, step_link, repair_transition |
| Intent and control | requirement_inventory, intent_requirement, plan_risk, competence_assessed, mode_selected, confidence_assessed, claim_fingerprint, overclaim_observed, control_decision, check_observed, question_dispatched, question_received, answer_checkpoint |
| Retained learning | failure_captured, memory_retrieved, memory_reused, knowledge_version, consolidation_finished, competence_tally, routing_policy, memory_manifest, memory_cost, memory_removed |
| Protection and activation | protected_snapshot, protected_tool, protected_breach, improvement_checked, candidate_proposed, candidate_gated, candidate_approval, candidate_activated, candidate_monitored, candidate_rollback, state_bound |
| Record | session_open, hook_observed, turn_open, edit_observed, turn_close, entry_started, entry_finished, review_invoked, request_observed, budget_snapshot, signal_calibration, limit_reached, terminal_assessed, claim_traced, score_dimension, composition_selected, loop_observed, session_close, disclosure_observed, event_schema_audit |

The registry lists every kind's exact extra fields and literal sets; the independent test fixture pins all five
tables. No behaviour of the owning packages is installed by registering their kinds.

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
Events without `w_version` keep their historical rules. A search of the release base 1744ed40 found no event
carrying that key.

`WriteResult` has `status` (`written`, `duplicate`, `missing`, `off`), `event_id`, `occurrence_id`, `seq` and
`missing` (closed codes). Optional absence names live in the stored envelope; the result includes them for a
written or duplicate event. The writer catches validation, lock, decoder and storage exceptions. It takes no
caller's result to modify. A failed reservation or append returns missing; an append that failed after reservation
does not reuse the position. Host interruption and process termination retain normal host semantics.
`written` means the record append returned True. The target run must already exist under this task, checked
before write admission or session creation. A False append is `append_failed`, never `written`.
Caller `at` must equal its own parse-and-render in the record's UTC format (`%Y-%m-%dT%H:%M:%SZ`) and be no later
than the writer's clock plus 60 seconds; noncanonical, empty and further-future values are `envelope_invalid`.

Omit `occurrence_id` to mint a new host occurrence. Save the returned digest and pass it on retry: a retry finds
the existing id before reserving another position. Identical calls without that id are separate occurrences.
`retry_of_event:H?` is accepted only in `entry_started`, the table that declares it. Retry callers must keep the
original session, run, kind and occurrence id. Before reservation the target chain is checked for that id:
another session's or historical event returns `event_id_conflict`; this session's equal event is `duplicate`.
Changed data or caller-supplied envelope fields return `retry_mismatch` without overwrite or reservation. Within
data, only `seq` is ignored. Writer-derived envelope `missing` names are ignored; when `at` is omitted, its
writer-generated value is ignored too. An incomplete close must be retried with the stored incomplete flags;
otherwise its data differs from the stored fact and is refused.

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

The sequence index is `ProjectRecord.root/sessions/<session_id>.json`. Its only fields are
`schema:workflow_session_v1`, `session_id`, `next_seq`, `current_task`, `closed`. Existing artifact/loop locks
precede the session writer gate, then the short sequence lock. Under that lock the existing whole-file writer
flushes and syncs the increment before append. The sequence lock is released before the existing run-chain writer
locks the chain. No model work occurs under a lock. The writer gate serialises concurrent typed writers across
runs and tasks, including bounds accounting. Sequence gaps remain visible. A close with gaps, a storage limit or
inconsistent declared event/entry/turn counts is stored with incomplete flags and closed missing codes.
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
the scan and append. A nonzero index without accounting is refused (`session_invalid`); the writer does not guess
which other runs a pre-accounting session touched. Cost if wrong: that old session needs a new session identity.
If a crash leaves accounting before the first index write, orphan accounting ages from its own mtime.
An append reads each listed run and the target at most once beyond the existing record append's own read; it
never scans unrelated tasks. Accounting has exactly the index's lifetime and is removed with it.

Bounds are 20,000 new events and 8 MiB of new bytes per session across runs and tasks. Byte accounting includes
the complete existing JSON ledger lines and LF separators for new session events, including envelope and chain
fields. Historical events do not consume the new allowance. The last 100 events and 64 KiB are reserved for
limit/end/missing markers. External limit markers may use part of that reserve; three positions and half the byte
reserve remain for a storage budget anchor, storage marker and close. Ordinary facts stop at the ordinary bound.
One `limit_reached` records omitted facts with `storage_limit`, and a later close stays incomplete. When no budget
anchor exists, the writer records an incomplete `budget_snapshot` with `execution_meter_unavailable`: its zero
execution fields are missing placeholders, not measured zero usage or execution caps. Storage enforcement uses
only the event/byte limits above. No settlements are merged into invented aggregates: an omitted settlement is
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
