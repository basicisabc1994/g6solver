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
| N | Finite nonnegative integer or float; bool refused |
| P | Finite float from 0 through 1; integers and bool refused |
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

`WriteResult` has `status` (`written`, `duplicate`, `missing`, `off`), `event_id`, `occurrence_id`, `seq` and
`missing` (closed codes). Optional absence names live in the stored envelope; the result includes them for a
written or duplicate event. The writer catches validation, lock, decoder and storage exceptions. It takes no
caller's result to modify. A failed reservation or append returns missing; an append that failed after reservation
does not reuse the position. Host interruption and process termination retain normal host semantics.

Omit `occurrence_id` to mint a new host occurrence. Save the returned digest and pass it on retry: a retry finds
the existing id before reserving another position. Identical calls without that id are separate occurrences.
`retry_of_event:H?` is accepted only in `entry_started`, the table that declares it. Retry callers must keep the
original run and kind as well as the occurrence id; a retry does not revise the stored fact.

Digest preimages are explicit where this writer makes them:

- An occurrence is `digest(["workflow.occurrence", uuid4_hex])`.
- An event id is the existing `digest(["workflow.event", run, kind, occurrence_id])`.
- A storage meter id is `digest(["workflow.storage", session_id])`. Its budget occurrence is
  `digest([session_id, "storage_budget"])`; the limit occurrence is `digest([session_id, "storage_limit"])`.
- `digest` hashes UTF-8 bytes of strict JSON, sorted keys, compact separators, using the existing ledger function.
  The existing chain hashes canonical event bodies and links entries with their existing hash rules.
- Caller-supplied `*_event` fields name event ids. Caller-supplied `*_sha256` fields name exact artifact bytes
  (`sha256`) or canonical structured data (`digest`). Their producer must document the preimage and serialization
  in its artifact contract. This stage does not guess those bytes, authenticate them or open them.

A digest names bytes. It is no evidence of content quality, execution, correctness, approval or delivery.

The sequence index is `ProjectRecord.root/sessions/<session_id>.json`. Its only fields are
`schema:workflow_session_v1`, `session_id`, `next_seq`, `current_task`, `closed`. Existing artifact/loop locks
precede the session writer gate, then the short sequence lock. Under that lock the existing whole-file writer
flushes and syncs the increment before append. The sequence lock is released before the existing run-chain writer
locks the chain. No model work occurs under a lock. The writer gate serialises concurrent typed writers across
runs and tasks, including bounds accounting. Sequence gaps remain visible. A close with gaps, a storage limit or
inconsistent declared event/entry/turn counts is stored with incomplete flags and closed missing codes.
`event_count` includes the closing event; turn and entry counts count `turn_open` and `entry_started` events.
Closing the index prevents later fresh events; retries still return the stored event.

Bounds are 20,000 new events and 8 MiB of new bytes per session across runs and tasks. Byte accounting includes
the complete existing JSON ledger lines and LF separators for new session events, including envelope and chain
fields. Historical events do not consume the new allowance. The last 100 events and 64 KiB are reserved for
limit/end/missing markers. External limit markers may use part of that reserve; three positions and half the byte
reserve remain for a storage budget anchor, storage marker and close. Ordinary facts stop at the ordinary bound.
One `limit_reached` records omitted facts with `storage_limit`, and a later close stays incomplete. When no budget
anchor exists, the writer records an incomplete `budget_snapshot` with `execution_meter_unavailable`: its zero
execution fields are missing placeholders, not measured zero usage or execution caps. Storage enforcement uses
only the event/byte limits above. No settlements are merged into invented aggregates: an omitted settlement is
missing. If the reserve itself cannot be written, the result is missing too.

`G6_WORKFLOW_RECORD=off` keeps the existing off meaning: no directory, index, lock or event is created by this
writer; the result contains `G6_E_WORKFLOW_RECORD_OFF`. Collection does not affect reading old events.
Session files follow the adjacent [storage policy](workflow_storage_policy.md), including shared-task deletion.

This record cannot show unobserved work, reconstruct source or answer text from hashes, establish artifact
authenticity, supply absent token meters, or establish check quality or oracle truth. Complete inventories also
need trustworthy external observations; matching recorded counts alone cannot establish that observation coverage.
