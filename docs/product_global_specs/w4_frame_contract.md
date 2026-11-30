# Host session frame

`g6.harness.session_frame` is a library seam. It installs no hooks and changes no
review outcome. W4b supplies the host adapters; W1 receives the review's budget.
All ordinary record, identity, persistence and scan failures become missing results
or a learning hold. Exceptions from the observed operation, including
`ContainmentFailure`, `ExecutionInterrupted`, cancellation and budget refusal,
propagate unchanged. No model, dialog, network, CLI, MCP or REST entry is added.

## Binding and event writes

`bind(session_id_raw, repo, task, base, *, client, phase) -> Frame | None` takes a
trusted host session id, never model prose. The session id is SHA-256 of its exact
UTF-8 bytes. Project/task identities come from `workflow.adapters.identities`.
The existing record opens or finds the task's `tool_calls` run for origin
`coding:<session digest>`; `base` is hashed as exact UTF-8 bytes, with the existing
empty convention. The record owns run creation, chain validation and session
sequence allocation. Record off or an unavailable run yields `None`.

`current()` and `use(frame)` use a restoring `ContextVar`. They never guess a
session from an arbitrary latest repository. An invocation has a separate context
variable, restored across nested entries and carried by existing copied contexts.
`Frame.boundary` supplies that invocation id without mutating another request's
frame. `repo` and `task` remain local attributes; event envelopes contain only the
resolved digests.

`write(boundary, kind, data, *, artifact_sha256="", refs=(), occurrence_id=None)`
calls `typed_writer.append_typed` with all the boundary's attribution. It returns
the writer's `WriteResult`, including off, missing and duplicate results. The
foundation's `EventBoundary` is unchanged. The frame's compatible boundary also
turns unexpected writer exceptions into a closed missing result.

`frame.hook(event)` accepts a closed event name or a normalised mapping containing
`event`, optional `input_schema`, `stop_hook_active` and `occurrence_id`. Other
mapping fields are discarded; literal fields still pass the closed validator.
Retain the returned occurrence id for retries, or pass the host's digest occurrence
id in the mapping. Distinct identical turns need distinct occurrences. This is an
internal normalised interface, not a claim about either client's live payload.

`with frame.entry(entry, operation_sha256, args_sha256) as observed:` writes a
start before dispatch, including dispatch that refuses, and a matching finish in
`finally`. `observed.start` and `observed.finish` retain the writer results. The
dispatcher can assign closed `status`, `code` and optional `result_sha256` fields
to this object; it never passes its full reply. Normal return defaults to
completed/none. Escaping errors, timeouts, containment failures and interruptions
get fixed codes and retain their original exception. A poll is an entry, not a
review. Operations and arguments are supplied digests, never reconstituted text.

`frame.open(*, settings_sha256=None, installed_manifest_sha256=None)` writes one
`session_open` across the session's runs. Bootstrap should supply the actual
nonsecret settings digest. Without it, the digest covers only canonical JSON
`["g6.session_frame.settings.v1", client]`: the frame's known configuration,
not an attestation of all G6 or client settings. The optional installed manifest
is absent unless supplied. `store_id` hashes canonical JSON
`["g6.session_frame.store.v1", project_id]`; it names this project's workflow
store, not a learning store. `hooks_observed` reports hooks already recorded at
open, rather than assuming that an MCP invocation implies a hook ran.

`frame.close(*, end="unknown", trustworthy_end=False, inventories_complete=False,
meter_complete=False, terminal_event=None)` counts this session's typed events,
entries and turns across retained runs. The writer checks those counts and sequence
coverage. Without explicit trustworthy end attribution the frame forces unknown
end and incomplete inventory/meter flags. A repeated close returns the held close;
it does not silently improve an earlier incomplete close.

`frame.bind_state(checkpoint_sha256, base_sha256, candidate_sha256, status)` binds
canonical JSON `["g6.session_frame.binding.v1", session_id, project_id, task_id,
checkpoint_sha256, base_sha256, candidate_sha256]`. A changed tuple or status links
to the last state event and increments its step index. A retry of the current
tuple/status returns a duplicate. Checkpoints are also the event artifact digest.
Changing task/base/checkpoint therefore cannot carry old evidence as fresh checks.
No receipt is restored or declared fresh by this helper.

## One bounded review

Use `with frame.open_review(trigger, checkpoint_sha256, *, cell_inputs=None,
minimum_seconds=0.0, cleanup_confirmed=False) as review:`. It returns a `Review`
object that must be entered before work, and can be entered only once. It opens
exactly one `SharedBudget`, with fast 60 seconds/2 requests/6 runs or slow
300 seconds/10 requests/30 runs. `review.budget` is the object passed to W1 and
every nested stage/retry. Its deadline starts at construction and is never reset.
`review.mode`, `competence`, `mode_result`, and `invoked` expose observation results.

W2a's `write_competence(boundary, cell_inputs)` and
`write_mode(boundary, competence_event_id)` are lazily imported. Only successfully
stored competence and mode facts can select fast. Missing writers, unavailable
observations or writer exceptions use slow and omit `review_invoked`. With both
facts stored, entering `SharedBudget.work` writes its initial snapshot; only that
stored snapshot and the mode event can anchor one `review_invoked`, immediately
before yielding the review. There is no guessed mode id or extra budget snapshot.
The checkpoint is also `review_invoked.artifact_sha256`.

Call `review.budget.stage(minimum_seconds=...)` for children and use its existing
reservation/backend APIs. Only `SharedBudget` emits budget, limit and request
events. `cleanup_confirmed` is a trusted supervisor fact, never inferred from a
normal return; its default is false. Interruptions taint the original meter even
when an enclosing caller catches them. A hook alone cannot establish cleanup.
There is no session-wide budget. Token capability is **unknown**; no character
count is converted to tokens and no whole-client cap is claimed.

## Protected snapshots and learning

`Frame(boundary, repo, task, *, client="unknown", protection_root=None,
attachments=None)` is also available to trusted bootstrap. The default protection
root is the running installation's source/package root (`src` here), never the
task repository. `attachments` must be an explicit immutable bootstrap tuple of
nonsecret paths inside that root. Unconfigured attachments (`None`) force partial
scans. An explicitly empty tuple is a bootstrap declaration, not discovered runtime
coverage. Required missing attachments, including an absent STOP identity, retain
the foundation's hold. Q12's proposed absent-STOP representation is not invented
here: its resolution is a later bootstrap responsibility.

`frame.snapshot(moment) -> SnapshotObservation` composes and scans the foundation
inventory and calls only `record_snapshot` for protected snapshot/breach events.
The first before manifest stays the baseline; later snapshots compare against the
previous observation. `frame.learning_allowed()` freshly scans and records
`pre_learning` each time. It requires complete matching baseline/current manifests,
stored observations, readable state, and no previously observed drift. Missing
baseline, partial scans, changed scope/bytes, record off/failure, monitor off or
`G6_LEARNING=off` holds learning. A protected breach remains held when bytes are
subsequently restored; it cannot be cleared by another hook.

Manifest state is a bounded (16 MiB) canonical JSON artifact in
`completion_hook.folder(session_id)`, named by the digest of canonical JSON
`["g6.session_frame.manifest.v1", project_id, task_id, run_id]` plus `.frame.json`.
The folder helper hashes the supplied digest again using its existing convention.
The artifact contains baseline/previous manifests and snapshot write status/id,
not task prose or file contents. Relative protected member names belong only in
this local artifact, never in events. Reads and replacement refuse links and
multiple-name files using existing storage checks; writes use the existing atomic
whole-file helper. Corrupt/oversize/unreadable state holds learning. Restored stored
manifests must match their ledger snapshot's set/content digests and counts; the
baseline must name the first before snapshot. Removed/stale ledger anchors hold
learning. Ledger drift facts also restore the learning hold after process restart.
Concurrent inconsistent sidecar replacement is not repaired into a complete claim.

This artifact is completion-session state, outside the workflow store. It needs
the session's cleanup/deletion treatment at W4b integration; this wave adds no
scheduler or lifecycle edits and claims no automatic expiry for these new files.

## Limits and integration obligations

The frame observes **G6's own entries only**. A `session_close` is complete only
with a **trustworthy end**, which a hook alone cannot supply. Hook-side hashing
**detects; it does not prevent** writes. Same-user shell bypass, immutable install
requirements, scan resource bounds, cached certificate discovery and race limits
remain exactly those of the foundation. Client-side installed hook/skill copies
are not hashed; only G6's shipped copies may be bootstrap attachments (Q13).
Linked and hard-linked installs retain the foundation's learning hold (Q12).

W4b must attach the context to verified hook/MCP boundaries, pass frozen bootstrap
attachments/settings, retain occurrence ids for hook retries, preserve actual
dispatch status on the entry object, and supply trustworthy end/cleanup facts only
when independently known. W2a's names/signatures must be checked on integration.
Q1, Q5, Q8 and Q16 are assumed as recommended: frame event ownership, W2a-owned
mode/competence, extended typed write wrapper, and one event per observed fact.
No live client protocol or release eligibility is established by this module.
