# Host session frame

`g6.harness.session_frame` is a library seam. It installs no hooks and changes no
review outcome. W4b supplies the host adapters; W1 receives the review's budget.
All ordinary record, identity, persistence and scan failures become missing results
or a learning hold. Exceptions from the observed operation, including
`ContainmentFailure`, `ExecutionInterrupted`, cancellation and budget refusal,
propagate unchanged. No model, dialog, network, CLI, MCP or REST entry is added.

## Binding and event writes

`bind(session_id_raw, repo, task, base, *, client, phase, protection_root=None,
attachments=None) -> Frame | None` takes a
trusted host session id, never model prose. The session id is SHA-256 of its exact
UTF-8 bytes. Project/task identities come from `workflow.adapters.identities`.
The existing record opens or finds the task's `tool_calls` run for origin
`coding:<session digest>`; `base` is hashed as exact UTF-8 bytes, with the existing
empty convention. The record owns run creation, chain validation and session
sequence allocation. Record off or an unavailable run yields `None`.
The two optional keywords pass directly to `Frame`. `protection_root=None` keeps
the installation root default; `attachments=None` means unconfigured, while an
explicit tuple, including `()`, declares the attachments.

`current()` and `use(frame)` use a restoring `ContextVar`. They never guess a
session from an arbitrary latest repository. An invocation has a separate context
variable, restored across nested entries and carried by existing copied contexts.
`Frame.boundary` supplies that invocation id without mutating another request's
frame. `repo` and `task` remain local attributes; event envelopes contain only the
resolved digests.
Limit: a frame, an entry or a review entered in one context and left in another leaves the first context's variable as it was; an entry's stale invocation id is not used.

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

`with frame.entry(entry, operation_sha256, args_sha256, *, occurrence_id=None) as observed:` writes a
start before dispatch, including dispatch that refuses, and a matching finish in
`finally`. `observed.start` and `observed.finish` retain the writer results. The
dispatcher can assign closed `status`, `code` and optional `result_sha256` fields
to this object; it never passes its full reply. Normal return defaults to
completed/none. Escaping errors, timeouts, containment failures and interruptions
get fixed codes and retain their original exception. A poll is an entry, not a
review. Operations and arguments are supplied digests, never reconstituted text.
A finish is written only for a start the record stored; otherwise its result is
missing and no finish is written. The context variable's set and start write are
inside the cleanup scope. The first matching exception row supplies the finish:

| Exception | Status | Code |
| --- | --- | --- |
| `KeyboardInterrupt` or `SystemExit` | `cancelled` | `stopped` |
| A class named `ExecutionInterrupted` in the MRO, with `stopped is True` | `cancelled` | `stopped` |
| A class named `ContainmentFailure` in the MRO | `error` | `isolation` |
| A class named `BudgetExhausted` in the MRO, including `BudgetRefused` | `refused` | `budget` |
| `TimeoutError`, including an interruption without a stop | `timeout` | `budget` |
| Anything else, including `GeneratorExit` | `error` | `internal` |

With a host occurrence id of 64 lowercase hex digits the invocation id hashes
`["g6.session_frame.invocation.v1", occurrence_id]`. Without one it hashes a fresh
UUID instead. A malformed id goes unchanged to the writer: the start is missing
with `envelope_invalid`, the body runs, and no finish is written.
The attaching part gives the host's occurrence id to the entry and writes a hook
at the same place on every delivery. With the same run, phase and arguments the
replayed start and hook are duplicates. The finish has another elapsed duration:
it returns missing with `retry_mismatch`, leaving the first finish stored.
A replay under other task text is another run. Another phase, or changed
`stop_hook_active`, yields `retry_mismatch`. A hook inside the entry on one
delivery and outside it on the other also yields `retry_mismatch`.

Limit: nested entries with one host occurrence id store one start and one finish; the finish is the first to leave (the inner), whatever the outer's status. W4b must not nest two entries with one occurrence id.

`frame.open(*, settings_sha256=None, installed_manifest_sha256=None)` writes one
`session_open` across the session's runs. Bootstrap should supply the actual
nonsecret settings digest. Without it, the digest covers only canonical JSON
`["g6.session_frame.settings.v1", client]`: the frame's known configuration,
not an attestation of all G6 or client settings. The optional installed manifest
is absent unless supplied. `store_id` hashes canonical JSON
`["g6.session_frame.store.v1", project_id]`; it names this project's workflow
store, not a learning store. `hooks_observed` reports hooks already recorded at
open, rather than assuming that an MCP invocation implies a hook ran.
The open goes to the run of the session's first stored typed event, or the bound
run if there is no such event. It adds no lock; equal retries use the writer's
existing gate and event identity. A retry mismatch is followed by one reread for
the stored open, which is returned as a duplicate when present.
The attaching part must record the hook before `open`.
Limit: when a hook opens a session before any event of that session is stored, and another hook of the same session on another task does so at the same moment, each can store a `session_open`.

`frame.close(*, end="unknown", trustworthy_end=False, inventories_complete=False,
meter_complete=False, terminal_event=None)` counts this session's typed events,
entries and turns across retained runs. The writer checks those counts and sequence
coverage. Without explicit trustworthy end attribution the frame forces unknown
end and incomplete inventory/meter flags. A repeated close returns the held close;
it does not silently improve an earlier incomplete close.
A close while this frame has an active entry returns a missing result and writes
nothing. It also refuses an active entry of another frame for this project and
session in the same context. This check does not cover an entry in another
process, or on another Frame object in another thread.
Close only at a trustworthy end of the session, never at the end of a turn.
Limit: a closed session records nothing more; a host that resumes a session under the same id after its close is not recorded.

`frame.bind_state(checkpoint_sha256, base_sha256, candidate_sha256, status)` binds
canonical JSON `["g6.session_frame.binding.v1", session_id, project_id, task_id,
checkpoint_sha256, base_sha256, candidate_sha256]`. A changed tuple or status links
to the last state event and increments its step index. A retry of the current
tuple/status returns a duplicate. Checkpoints are also the event artifact digest.
Changing task/base/checkpoint therefore cannot carry old evidence as fresh checks.
No receipt is restored or declared fresh by this helper.
Limit: two `bind_state` calls of one session at the same moment can store two states with the same `step_index` and parent.

The frame reads only its session's accounting runs plus the bound run, in sorted
order. It takes the writer gate alone to read accounting, releases it, then reads
one run chain at a time. Record off reads nothing; an absent bound run takes no
gate and creates nothing. Foreign sessions' events in those runs are excluded.
Limit: a damaged run that the session itself has touched stops `open`, `close`, `bind_state` and the restore of the saved state for that session, as it stops the writer.

## One bounded review

Use `with frame.open_review(trigger, checkpoint_sha256, *, cell_inputs=None,
minimum_seconds=0.0, cleanup_confirmed=False) as review:`. It returns a `Review`
object that must be entered before work. A left review cannot be entered again. It opens
exactly one `SharedBudget`, with fast 60 seconds/2 requests/6 runs or slow
300 seconds/10 requests/30 runs. `review.budget` is the object passed to W1 and
every nested stage/retry. Its deadline starts at construction and is never reset.
`review.mode`, `competence`, `mode_result`, and `invoked` expose observation results.

The single `_control` adapter lazily imports W2a. It derives a feature cell from
`cell_inputs`' five keys: `language`, `ast_kind`, `test_loading`, `risk` and
`oracle_mask`. It reads the registry once and calls
`assessed = write_competence(boundary, cell, registry)`. After that write is stored,
it computes `known = competence(cell, registry)` and calls
`write_mode(boundary, risk, known, False, competence_event=assessed.event_id)`
using W2a's adopted final signature. The third position is the competence mapping,
while `assessed` is the write result. No caller supplies novelty or contradiction.
The mode comes from `cold_mode(risk, novelty(known), False)[0]`; the pure cold
rule still takes a novelty word. `novelty` returns `seen` for reason `measured`,
`unseen` for reason `unseen`, and `unknown` otherwise without raising.
Until W2a's repair is integrated this adapter is exercised with stand-ins for
the final signatures. Only successfully
stored competence and mode facts can select fast. Missing writers, unavailable
observations or writer exceptions use slow and omit `review_invoked`. With both
facts stored, entering `SharedBudget.work` writes its initial snapshot; only that
stored snapshot and the mode event can anchor one `review_invoked`, immediately
before yielding the review. There is no guessed mode id or extra budget snapshot.
The checkpoint is also `review_invoked.artifact_sha256`.
Inside an entered review of this project and session, `open_review` returns that
same review. The nested arguments are unused and unrecorded: the nested caller
sees the outer trigger, checkpoint, mode, budget and invocation result. Entering
it increases a depth; the outer exit alone leaves the scope and resets the review
context. An interruption during the invocation write also leaves the work scope.
A review opened where the context was not carried, such as a fresh thread,
gets a meter of its own.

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
nonsecret paths inside that root. Unconfigured attachments (`None`) scan nothing,
write no protected event, return a missing snapshot and hold learning. An
explicitly empty tuple is a bootstrap declaration, not discovered runtime
coverage. Required missing attachments, including an absent STOP identity, retain
the foundation's hold. Q12's proposed absent-STOP representation is not invented
here: its resolution is a later bootstrap responsibility.

`frame.snapshot(moment) -> SnapshotObservation` calls only `record_snapshot` for
protected snapshot/breach events. The first `before` composes and hashes the full
inventory and stays the baseline whatever its status. After restoring a stored
baseline, another `before` returns its id as a duplicate: no scan, event or file
write. An unstored baseline is never replaced; another `before` still attempts
an observation. `after` and `pre_learning` make no scan or event when state is
invalid or the baseline is absent, unstored or incomplete.

Every recorded snapshot hashes every member's bytes in that call. The saved
composition is the latest complete one, including one composed after a recorded
difference. A Stop tries the foundation's `rescan` against that inventory; only
a complete hash result matching its saved manifest and set digest is returned.
Otherwise it composes and scans afresh, including when `rescan` is absent or
raises. Differences and breach kinds compare against the latest recorded snapshot whose manifest the frame holds: after a failed save, a later process compares with the last saved one unless the bytes equal the newest recorded snapshot.
One drift produces one `stop_improvement` breach; later snapshots
still record observations, with no second breach for the same difference.

`learning_allowed()` returns false without scanning after a recorded breach.
Otherwise it records `pre_learning`, subject to the reuse window below. It
requires complete matching baseline/current manifests,
stored observations, readable state, and no previously observed drift. Missing
baseline, partial scans, changed scope/bytes, record off/failure, monitor off or
`G6_LEARNING=off` holds learning. A protected breach remains held when bytes are
subsequently restored; it cannot be cleared by another hook of the same project and session.
A new host session lifts the hold: its first before snapshot is a new baseline. Nothing a hook, a task text, a run or a process of the same project and session does lifts it, and neither does putting the bytes back or removing the saved state.
Limit: a hold whose snapshot was never stored is kept in the saved state; if the save of that hold also fails, the hold is kept only in the process that saw the drift.
Limit: a process whose save has failed since before the saved state first existed reads a removed saved state as not held, so removing it can lift a hold that another process of the session saved.
Limit: the hold is kept per project and session: a hook of the same host session bound to another project (another repository, or another worktree of one) takes its own baseline and can learn.
A drift (a difference other than `missing_manifest`) observed while the monitor is off (snapshot `off`) also sets the saved hold. Putting the bytes back before the monitor is switched on stays held.

Manifest state is a bounded (16 MiB) canonical JSON artifact in
the completion session folder, named by the digest of canonical JSON
`["g6.session_frame.manifest.v1", project_id, session_id]` plus `.frame.json`.
There is one saved state per project and session. The folder name is the first
32 hex digits of SHA-256 of the session digest's UTF-8 bytes.
The artifact contains baseline/previous manifests, snapshot write status/id, and
the sticky boolean `held` for an observed drift whose snapshot was not stored
or a saved state that could not be validated during a save,
not task prose or file contents. Relative protected member names belong only in
this local artifact, never in events. Reads and replacement refuse links and
multiple-name files using existing storage checks; writes use the existing atomic
whole-file helper. Corrupt/oversize/unreadable state holds learning; removing a saved state on purpose also holds learning until a new host session. Restored stored
manifests must match their ledger snapshot's set/content digests and counts; the
baseline must name the first before snapshot. Removed/stale ledger anchors hold
learning. Ledger drift facts also restore the learning hold after process restart.
Concurrent inconsistent sidecar replacement is not repaired into a complete claim.
A save merges the saved hold and replaces the state under the session writer lock;
lock or read OS errors, including a status error from the first status read once the lock is held,
leave the save pending and are retried; a refused file (such as a link or a hard link), or a status
error from the plain-file check before the lock, leaves it pending without a retry (a status error the
existence test before the lock absorbs reads as no file there, and the save goes on to the lock); a
status error from the plain-file check once the lock is held reads as held.
The record restores the session's hold before the saved file is looked at, across
all of its accounted runs. A stored observation is returned even if the manifest
save fails. The frame tries a save up to three times, waiting 0.02 and 0.05 seconds
after the first two OS errors; each save attempt can also wait up to the session
writer gate's 5 s timeout. A snapshot under contention can take about 30 s (up to six writer-gate waits of 5 s each), and `learning_allowed` can add the same again.
Learning stays held until a save works. In-memory
state survives that failure; after restart, a matching newest recorded snapshot
supplies the previous anchor so that the same drift gets no second breach.
The saved manifest is read and written only through a session folder that is not
a link: the check is made on the unresolved path below the resolved home. A link
above G6's own root is the person's and is followed; a link at or below what G6
creates is refused. The file must also have one name only.

The inventory has its own optional file in that same folder, named by canonical
`["g6.session_frame.inventory.v1", project_id, session_id]` plus `.inventory.json`.
Its six fields are `schema`, `patterns`, `bound`, `complete`, `attachments`, and
`paths`, with a 16 MiB cap. It stores neither root nor file hashes. Its policy,
attachments and current record-root identity must reproduce the set digest of
the latest complete saved manifest; paths must match that manifest's entries.
That manifest must itself have a stored record anchor and a valid first-before
baseline. Missing, damaged, linked, foreign or unanchored inventories cause a full
composition and never hold learning by themselves. Failed inventory saves change
no observation. No hashes are cached; no background process or timer is added.

Measured on one Windows desktop under load on 2026-11-30, with G6 alone in its folder: the first prompt's composition and hash took 4.2 seconds (5.0 at worst) on files already read once and 11.0 seconds (11.3 at worst) on freshly written files; a hash pass took 0.9 seconds (1.1 at worst) and 2.2 seconds (2.4 at worst). These are measurements, not promises; the foundation's allowances are the bounds.

Limit: inside one process, a call to `learning_allowed()` made less than 5 seconds after a stored, complete `pre_learning` observation that matched the baseline reuses that observation: it scans nothing and writes no event, so a protected file or the saved state changed inside those 5 seconds is not seen by that call.

Cost: a learning write can follow such a change by up to 5 seconds; the next check after the window records the difference and holds learning.

Reuse is per frame, requires record and monitor on, and ends with any other
snapshot. The learning switch is evaluated on every call. A newly bound frame
never reuses an observation from another process.

Limit: a session whose first snapshot was not complete has that one snapshot and no later one.

Limit: a session whose first `before` snapshot runs with the monitor off keeps that unstored baseline and cannot learn after the monitor is switched back on.

Limit: on an installation whose scan is not complete, every snapshot after the first also stores a `protected_breach` with action `hold_learning`; count drift by action `stop_improvement`.
Under the adopted baseline hold, the frame takes no later snapshot in that
session, so that repeated incomplete-scan breach does not arise there.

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

W4b must attach the context to the hook and MCP boundaries the owner has checked, pass frozen bootstrap
attachments/settings, retain occurrence ids for hook retries, preserve actual
dispatch status on the entry object, and supply trustworthy end/cleanup facts only
when independently known. W2a's names/signatures must be checked on integration.
Q1, Q5, Q8 and Q16 are assumed as recommended: frame event ownership, W2a-owned
mode/competence, extended typed write wrapper, and one event per observed fact.
No live client protocol or release eligibility is established by this module.

## Improvement check (W4c)

`observe(frame, "snapshot", "before")` and `observe(frame, "snapshot", "after")`, the
prompt hook's opening call and Stop's closing call, are each followed by one
`improvement.check(frame)`; so is the end of `reviewing("mcp")` with a current frame.
A direct `Frame.snapshot` call is not. The check is an observation: it starts only
within the active allowance and its failure changes nothing. `Frame.protection()`
returns the recorded drift (a `changed` snapshot or a `stop_improvement` breach), the
newest snapshot event and the newest such breach; a hold, or a record that cannot be
read, is not drift. `snapshot("pre_activation")` needs a stored complete baseline.
Limit: `Frame.close()` does not call the check.

After Stop's `after` check, the optional draft adapter calls `improvement.propose`
and `improvement.gate` when standing and `learning_allowed()` admit them. Its fixed
rule selects declared optional checks, or appends one fixed requirement reminder;
session prose is not used as generated prompt text. The session, task and newest
review/state event bind its round, with the run as fallback. An already opened
round is not drafted again. Failures leave the hook's reply unchanged. Gating uses
the existing confirmed workflow and its improvement budget; tests supply fake
review execution. Approval, activation, monitoring and rollback remain on the
existing Python surface, with no new MCP tool or automatic approval/activation.
