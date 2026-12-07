# Hook and MCP protection observations

The prompt and Stop hooks use W4a's session frame for both Claude Code and Codex.
The running installation root is the parent of the `g6` package (`src` in this
checkout). Bootstrap supplies `session_frame.INSTALL_ATTACHMENTS`: shipped skill
sources, harness data (including calibration/router admission), hook sources,
shared bounds, stop policy and the five shipped certificate manifests. The
foundation composes these with its existing protected union. Task and tool inputs
cannot add attachments. Missing or unsafe required members hold learning.

Only nonsecret files inside that installation are eligible. Nothing under client
homes (`~/.codex`, `~/.claude`), keys or `.env` is opened or hashed by this adapter.
Installed client-side hook and skill copies are not hashed. External runtime split
descriptors/settings and a home STOP file are not inspected; their frozen identity
and any required absence attestation remain bootstrap/launcher responsibilities.
The immutable shipped stop-policy source is included; it is not an attestation
that a runtime STOP file is absent. No hook clears the stop switch.

On a repository prompt, the frame records the observed hook, opens the session
once, binds an available task/base/patch checkpoint, opens a host turn and takes
the before snapshot before scouts run. Empty prompts and prompts outside a
repository retain their prior behavior. Appended/rearmed tasks retain the loop's
existing identity rules. A new binding is recorded when its checkpoint changes.
The existing patch reader supplies checkpoints; unreadable checkpoints are absent,
never fabricated from task prose. Patch digests are not quality evidence.

Stop records its observed hook (including `stop_hook_active` when supplied), puts
one entry pair around its existing dispatch and runs `loop.advance` unchanged
inside `session_frame.use(frame)`. Its finally block takes the after snapshot,
including on interruption. Snapshot drift is recorded by the foundation and holds
learning without changing the step, verdict, reliability or report. A task
checkpoint change can record `edit_observed` as `snapshot_only`; its file count is
the current patch's changed-path count against the bound base, including both
rename endpoints, not a census of tool actions since the last Stop. Repair
continuations keep the host turn open; a terminal Stop closes it with status
`unknown`, without a checked receipt or a delivery claim.

No Stop is a session-end signal. This adapter does not close the session index at
Stop, so a later prompt or repair can reuse it. SessionEnd is not registered here;
the frame's close API remains available only to a later observer of an actual end.
Absent trustworthy end, inventory and execution-meter receipts, no complete end is
claimed. An interrupted Stop cannot establish a complete end.

The shared `pretool` module entry is unregistered in every shipped hook definition.
The same observer runs at the start of the existing post-tool adapter, which keeps
its existing repair hints. Native Claude Code `Write` requires string `file_path`
and `content`; `Edit` requires string `file_path`, `old_string`, `new_string`.
Only Edit's optional boolean `replace_all` is additionally recognized; unknown
keys or field types leave the operation unresolved.
Their input reference is the client's [PreToolUse input documentation](https://code.claude.com/docs/en/hooks#pretooluse-input)
and [PostToolUse input documentation](https://code.claude.com/docs/en/hooks#posttooluse-input).
These are documented schemas, not a checked live capture. All other schemas,
including move/delete/notebook and Codex typed tools, remain `other`; shell tools
are `shell`. Shell commands are never parsed for an authoritative destination.

Native paths resolve under the host repository or installation root, using the
foundation's alias/link/hardlink checks. Classification uses a freshly composed
protected union. Permitted task edits are `allow`; protected/unsafe native edits
are recorded as `deny_protected`/`deny_unsafe_path`. Shell/general tools are always
`unresolved_tool`. Every classification has `protocol=unverified`. The observer
always returns `{}` and sends no denial field or permission decision. Without a
host tool id, an observation has a fresh occurrence identity and cannot establish
pre/post pairing. No source path, content or shell command enters a typed event.

MCP review submission gets an entry pair before dispatch, and the existing Jobs
context copy carries its frame into execution. Submission can finish `pending`;
the compact completion callback has its own rendering entry pair. Neither is a
second review invocation. Polls use `job_poll`, never `review_invoked`, and recover
only the frame retained with their opaque job id (up to 64 retained job bindings,
matching Jobs' retained-result bound). A callback from an originally unbound call
cannot acquire a session later. Session recovery requires the exact repository
and resolved task, a recorded binding and a live index naming that task; multiple
matching open host sessions are ambiguous and yield missing attribution. No new
session is created for an unbound MCP call. Legacy workflow observations continue
as before; new coding-session events require a frame.

Review orchestration consumes `session_frame.current()` and `Frame.open_review`;
the latter owns the one shared review budget, including nested stages. This hook
attachment creates no component budget or session-wide meter. The I1 trial has no
review-orchestrator consumer of this seam; W1b owns that integration and request/run
accounting. Attaching a frame alone does not demonstrate physical-send enforcement.
Token limits for the client are not enforced or measured here.

`G6_WORKFLOW_RECORD=off` removes frame observation work and preserves the existing
hook reply. Record/index/snapshot/entry failures are nonfatal to dispatched work;
work interruption and containment exceptions still propagate. The protected
monitor off control suppresses extra protected observations, never an existing
learning hold. It is not permission to learn without required attestations.

Hooks run outside the client's sandbox and detect; they do not prevent. A shell
can bypass them. Prevention needs a trusted read-only installation. PreToolUse,
PostToolUse and SessionEnd payloads remain documented and unconfirmed until the one
authorized capture. A turn inventory is not complete. Headless execution and a
Stop `systemMessage` establish no delivery or person approval. Neither this part
nor its offline tests authorize a client run, network request, new tool/REST path,
policy calibration or prevention claim.
