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
   candidate and `improvement.gate(proposal_digest)` evaluates and decides it.
3. The person approves in the client's dialog (`metaharness_approve`). That existing
   surface writes the bound receipt and activates; this module does neither.
4. `improvement.approve(decision_digest)` and `improvement.activate(decision_digest)`
   validate and record what the person did. `improvement.monitor()` runs the existing
   monitor and records it; `improvement.rollback()` records a rollback the person made
   (`metaharness_rollback`).

`improvement.check(frame)` is the only call the hooks reach. `session_frame.observe`
calls it after the prompt hook's `before` snapshot and after Stop's `after` snapshot,
and `session_frame.reviewing("mcp")` calls it when a bound MCP review ends. A direct
`Frame.snapshot` call does not. It reads what G6 recorded under its own state folder,
loads no workflow code, never fails its caller, and writes `improvement_checked`,
also when the protected monitor is off. With the record off nothing is written.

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

`activate` records `candidate_activated` only when the approval is recorded, the
store's head is that person's activation of exactly this decision and candidate, a
`pre_activation` protected snapshot is stored without drift, and the limits have room.
It is provisional and names the previous approved version and its profile digest.

## Limits, durable across restarts

At most 3 proposal attempts per round and per 24 hours, 1 recorded activation per
round and per 24 hours, and 4 rounds. Counts live in a hash chain under G6's state
folder, written under an OS lock before the work they count; a clock that moved back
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

## Stated limits

- A person's approval cannot be given in a headless session: such a session records
  `draft_only` or `waiting_person` and nothing is activated.
- The activation limits are recorded, not enforced: the existing surface activates on
  the person's approval before this module sees it. Enforcing them needs one call in
  `metaharness/surface.py`, which this part does not change.
- After protected drift the record is `partial` while a provisional version is still
  the head: the person moves the head back in the client's dialog.
- Nothing here clears a `stopped` standing; that is owner maintenance of the state chain.
- `Frame.close()` has no hook caller at this base, so Stop's closing snapshot stands
  in for session close.
- `monitor()` and the other between-round calls have no hook or MCP caller; nothing
  drafts a candidate from round summaries by itself.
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
