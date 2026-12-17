# W2a control data and self-view contract

These functions observe supplied facts. They make zero model requests, use no network, execute no checks,
and change no review outcome. The write adapters call `EventBoundary.write` at most once and return its
`WriteResult` unchanged. A writer called with its declared parameters, given a value it cannot use, returns the writer's
`missing` result with `internal_error` and stores nothing; no writer so called raises an exception derived from `Exception`.
With recording enabled and otherwise valid inputs, an invalid plain built-in value a writer passes through unchanged
(such as `risk="R3"`) is refused by the boundary as `field_type`. A list or tuple whose `len()` reports more than
50 items is refused as `item_limit` before key and field-type validation (a subclass that overrides `len()` can instead
reach the `field_type` refusal or the `internal_error` guard); the payload itself is also capped at 50 fields.
The schema's other refusal codes are `unknown_kind`, `data_type`, `unknown_key` and `required_key`. Boundary guards can
instead return `off` with `G6_E_WORKFLOW_RECORD_OFF`, or `missing` with `envelope_invalid`, `append_failed` or
`internal_error`; these examples do not replace its other envelope, session, record, lock and storage checks.
When `delivered != "none"`, a summary that is not the template is refused by the self-view writer as `field_type`;
when `delivered == "none"`, the summary argument is not read. Host interruption keeps normal Python semantics.
Hooks, artifact persistence, delivery switches, enforcement and continuation budgets
belong to W2b.
The four outcomes and three reliability states are unchanged.

## Frozen tables and scope

`control_data.feature_cell(language, ast_kind, test_loading, risk, oracle_mask)` returns `(scope_id, schema_sha256)`.
Languages are `python,other`; AST kinds `function,method,module,mixed`; test loading `yes,no,unknown`; risk
`low,medium,high,unknown`. Oracle mask is an unsigned safe integer, with bit assignment supplied by the caller's
oracle inventory. Invalid feature values raise `ValueError('invalid_feature')`; they are never hashed as text.
`risk(text)` calls only the shared `risk_signals.classify(text)` interface, maps R0 to low, R1 to medium, R2/R3
to high, and makes errors/unknown tiers unknown. Absent, non-text or empty task text is `unknown`; a text with no
signal word is `medium`. No classifier reason text enters these observations.

`read_registry(path=None)` and `read_confidence_table(path=None)` read local JSON without writing. Defaults live
beside this module in `data/`. Each read is capped at 1 MiB, checks a one-second deadline, rejects duplicate JSON
keys/nonfinite constants, decodes through the shared guarded decoder, and returns `None` on any error. Schema
validation happens in the consuming pure function.
There is no cache or session learning. Like any synchronous read, a blocked OS read cannot be preempted here.

Frozen scope registry shape (all keys exact):

```json
{"version":1,"schema_sha256":"<feature schema digest>","cells":[
  {"scope_id":"<feature cell digest>","schema_sha256":"<feature schema digest>","n":20,"correct":18}
]}
```

`competence(cell, registry)` uses exactly one matching row, n >= 20, and correct/n >= 0.80; it never pools.
There is one row per scope id: a second row for a scope id, or a row whose schema digest is not the table's,
makes the registry invalid and every cell unknown. `FEATURE_SCHEMA` cannot be changed after import.
Missing, empty, stale or malformed registries yield `outside_scope='unknown', n=0`; a demonstrated matching row
yields a boolean. A missing row in a nonempty current registry is unseen. Low n and below-threshold rows are
outside measured scope. The caller must supply a registry bound to its current runner/candidate/family/phase:
the specified two-argument interface has no independent context identity to compare. This part does not certify
that caller binding. Both tables ship empty, so no measured competence is claimed at installation.

`outside_scope` in the event means no demonstrated cell covers the change; read
`reason` to tell an unseen cell from an unmeasured installation.
The function's return value keeps three states: `True`, `False`, `"unknown"`. `novelty(competence)` is `seen` for
`measured`, `unseen` for `unseen`, `unknown` otherwise, including an unusable argument; it never raises.

Frozen confidence table shape (all keys exact):

```json
{"version":1,"target":"locked_patch_oracle_correct","cells":[
  {"outcome":"defect_detected","phase":"repair","family":"codex",
   "candidate":"<candidate digest>","n":20,"correct":3}
]}
```

`confidence(outcome, phase, family, candidate, table)` matches all four cell axes exactly. Counts are unsigned
safe integers, correct <= n; duplicate cells, extra keys and version/target mismatches are unavailable. n < 20
is unavailable with n=0 and correct=0, with no numeric confidence or hit rate. Numeric field completeness cannot
be supplied instead of a table. Every measured outcome gets `confidence_correct=correct/n`, including reject.
Only `supported_within_scope` gets hit rate correct/n and `defect_detected` gets (n-correct)/n. Other outcomes
carry no verdict-correctness hit rate. An unavailable cell never produces 0.5 or a refusal.

`cold_mode(risk, novelty, contradiction)` is slow for high/unknown risk, novelty other than seen, or contradiction;
a contradiction that was not observed also routes slow. Only `contradiction is False` allows fast. Fixed reason
priority is risk, novelty, contradiction, fallback. No clock or history is read.
Limit: `choice_reason=contradiction` says a contradiction was observed or its observation was missing; the event does not tell the two apart.
`advice(confidence, outside_scope, contradiction)` returns only slow or advise, threshold 0.80, calibrated false,
zero extra continuations, and never raises. It reads a number only from a mapping with `available is True`,
`reason=measured`, unsigned safe integer `n` of at least 20, a table digest and a valid probability.
A measured confidence below threshold, outside_scope true or an executed contradiction requests slow.
An exception reading confidence makes it unavailable; an exception reading contradiction counts as true.
`None` is not an executed contradiction for advice. Other cases record advice. W2b adds event references,
class admission and any ask/defer behavior.

`write_competence`, `write_mode`, `write_confidence` emit the registered rows. Mode always uses cold_rule.
`write_mode(boundary, risk, competence, contradiction, *, competence_event, self_view_event=None)` takes the
competence result where it formerly took a novelty word. It stores `cold_mode(risk, novelty(competence), contradiction)`.
The caller passes the value `competence(cell, registry)` returned for the same cell and registry that
`write_competence` wrote as `competence_event`. A caller needing the mode computes
`cold_mode(risk, novelty(result), contradiction)[0]` from the same inputs.
Limit: `write_mode` does not read the record to check that the competence result it is given produced the event it cites.
An optional mode self_view_event is included only if it already exists as self_view in the boundary's task/run
and session. Unknown/foreign references are omitted without changing the mode; the typed writer records absence.

## Self-view

`self_view.self_view(events, history=empty, *, clock)` accepts a materialized sequence from
`record.events(task=..., run=...)`, preselected by its caller to one coding session. It rejects mixed explicit
session ids or projects. Text or bytes given as the events are unavailable. It reads the newest at most 2,000 events.
Typed rows of two sessions in one run make the view unavailable. W2b filters the run's events
to its own session id before it calls `self_view`, and keeps the rows that carry no session id. Under lead ruling W2A-P (2026-11-30),
"this session's typed events" includes version-1 typed observations plus the workflow record's existing
`prediction` and `hypothesis_reassessed` kinds, with the schemas `diagnose.py` writes. No other legacy kind
is added to the reading rule; no registry row or existing writer changes. The existing direct-id
`check_observed` path is accepted for the hypothesis join described below.
History is called with the repository's project digest, read-only; prior-session outcomes cannot inflate this
session's execution counts or affect bytes. No referenced artifact is opened. Callbacks must be nonblocking.

The deadline covers event selection/processing and reduction; hits yield partial with bounds `events` and/or
`time`. A `limit_reached` of category `storage` or `events` makes the view partial with bound `record_storage`
or `record_events`. Bounds are ordered `events`, `time`, `record_storage`, `record_events`, without duplicates.
A clock reading that is not finite is the time bound reached; then every inventory count is unknown.
Exceptions yield unavailable with no exception text, and never escape. Host interruption keeps normal
Python semantics. A synchronous function cannot interrupt a clock/history callback or OS operation that never
returns; a literal wall-time guarantee for arbitrary callbacks is not established. No worker/thread is started.

The returned frozen dataclasses contain only closed literals, counts, digest tuples or explicit unknown `None`.
Requirements use the newest inventory and its bound requirement ids. An invalid `intent_requirement` is one
of its inventory's `count` rows and is not a requirement. W2b's `requirement_inventory.count` counts every row it writes for that inventory, valid or not.
A complete inventory's total counts only requirements; an incomplete inventory keeps the inventory's count.
Only requirements can be checked, established, listed as not established, or traced as requirement sources.
Execution links must name an earlier executed check with matching identity. Positive admitted patch passes
establish requirements; a requirement that an open finding names is not established. A base-side pass cannot repair a patch finding.
Limit: a finding is repaired only by a patch-side pass of its check recorded after the authority decision that admitted it; a pass recorded between the failed run and that decision leaves the finding open.
A retrieval counts and is traced only when `admitted` is true; even a refused retrieval observes the retained inventory.
Retained execution links must join an earlier counted retrieval and executed check with matching check digests.
Repeated-unchanged count is the newest valid `loop_observed`: its repeats when the patch is unchanged, 0 when
it says the patch changed. Only that newest row can be a source, and only above 0; missing valid observation stays unknown.
The latest session budget, when complete, uses the maximum used/cap ratio: >= 1 exhausted, >= 0.80 low, otherwise ample.
Missing/incomplete meters are unknown, including an incomplete latest snapshot after an earlier complete one.
Missing inventories produce partial and a closed not_observed list. Absence of a record is never a zero.

Only the closed fields `hypothesis`, `explanation`, `rule`, `observable`, `expected`, `result` and `standing`
are read from those two kinds. A hypothesis id is 32 lowercase hex characters. Prediction rule, explanation,
expected result and observable must match `diagnose.RULES`; reassessment result must be one of
`retained,revised,retired,unresolved`, and standing, when present, must be a code those rules can write.
Missing required fields or a value outside these literals makes that event unreadable: it is not counted or
traced, status is partial, and predictions/hypotheses are named in not_observed. Readable rows still contribute
their counts. No field value is copied into the view or summary; only counts and event ids leave the reducer.

The prediction and hypothesis fields stay unknown, with both inventories not observed, until a readable
prediction exists for the session's task and run. A readable reassessment whose hypothesis has no readable
prediction among the events (in another run, outside the newest 2,000, or never recorded) leaves both inventories
not observed and every prediction and hypothesis count unknown; no prediction or reassessment is traced.
Cost: one such reassessment hides the counts of every other hypothesis in the run.
Otherwise, per hypothesis id with at least one readable prediction:

- made counts hypotheses, rather than explanation rows. The first recorded prediction is the rule's own
  explanation, following `diagnose.reassess`.
- checked counts latest recorded reassessment results retained, revised or retired.
- failed counts latest recorded results revised or retired.
- failed_not_rechecked contains the first prediction event id for each failed hypothesis with no later
  check_observed for that hypothesis and the same observable. It contains at most 50 event ids in first-prediction
  order. `failed_not_rechecked_count` is the full count before that cut, and the summary prints it;
  failed remains the full failed count over the bounded input. A `check_observed` whose result is `unknown`
  clears nothing. A later known recheck clears this list entry without inventing a newer reassessment or
  changing the recorded failed count.
  Limit: a `check_observed` row whose result is not text makes the view partial when the result can be hashed
  (such as `0` or `None`) and makes the whole view unavailable when it cannot (such as a list or a mapping).
- hypotheses standing counts no reassessment, unresolved, retained or revised; refuted counts retired.

Latest and later use the supplied record order, which ProjectRecord.events preserves within a run; timestamp
strings do not reorder events. The session_open frame supplies the task/run binding (otherwise the caller's
preselected typed record supplies it). Predictions, reassessments and rechecks of another task/run do not count.
W2b's check_observed writer must set hypothesis to SHA-256 of the UTF-8 bytes of the recorded 32-character
hypothesis id, as 64 lowercase hex characters. The existing direct-id path also joins when hypothesis equals
the original 32-character id. Unrelated 64-hex ids never join.
Under lead ruling W2A-P3 (2026-11-30), only the self-view's recheck join uses this closed diagnose-to-registry
observable mapping; either spelling names the same observation:

| diagnose spelling | registry spelling |
| --- | --- |
| accepted_check_at_base_commit | accepted_check_at_base_commit |
| next_run_after_the_setup_is_changed | next_run_after_setup_is_changed |
| next_review_after_the_answer | next_review_after_answer |
| next_round_after_the_intent_is_stated | next_round_after_intent_stated |

Different known observables do not match. Unknown strings are not mapped and cannot clear a failure.
This mapping is local to this join; diagnose, the registry and all writers retain their existing spellings.

Prediction and reassessment rows have no session id; they are scoped to the frame's task and run.
Cost: a prediction recorded in the same run by another session is counted in both sessions' views.
A hypothesis whose latest reassessment is unresolved counts as standing.
Cost: standing includes unresolved hypotheses; it does not assert their explanation held.

`canonical_bytes` is `ledger.canonical(dataclasses.asdict(view)).encode('utf-8')`; view_sha256 is SHA-256 of those
bytes. It excludes clocks, history contents and repository text. Source ids refer only to supplied events,
newest first, unique and capped at 50; truncated states whether sources were omitted. Sources include the
prediction rows and latest reassessment on which a nonzero failed or refuted count rests. Counts still cover the
whole bounded input. Deadline-degraded results explicitly state their bound.

`summary(view)` uses one fixed English template, at most 600 characters, starting `G6's record of this session.`
It emits counts, closed state names and explicit unknowns. It does not interpolate requirement text, repository
text, paths, test names, content or arbitrary ids. Forged string fields become unknown. The summary gives no
instruction or correctness assurance. The word `verified` is not emitted by this template.

`write(boundary, view, *, point, delivered, summary)` emits at most one self_view event. It stores `delivered`
exactly as given. When `delivered != "none"`, summary must be a plain string exactly equal to `summary(view)`;
otherwise it returns `missing` with `field_type` and stores nothing. Exact text is hashed as SHA-256 of its
UTF-8 bytes, with its character count. When `delivered == "none"`, the summary argument is not read,
summary_chars is 0 and there is no digest. An unavailable view follows these same rules.
W2b passes the summary's own bytes, exactly as `summary(view)`
returned them, and nothing around them: text joined before or after is refused and nothing is stored.
With an unavailable view W2b delivers nothing and passes `delivered='none'`.
This writer does not store the summary artifact or assert delivery happened; W2b supplies that observation
and owns artifact custody.

## Stated limits

A measured-support boundary is not out-of-distribution detection. An unmeasured cell has no confidence;
emission is not calibration. The cold rule is not a trained router. G6 cannot show the agent read or used the
summary. Absence of a record is never a zero. The registry and confidence table ship empty. No current task's
truth is consulted and no weight, threshold, ordering or template learns from this view.

Limit: `test_integrity_compromised` carries no `outcome_hit_rate`; the reject reading is applied to `defect_detected` only.
Cost: a mode write that names a self-view reads the run once more before the typed writer reads it.

Digest preimages: schema_sha256 hashes FEATURE_SCHEMA via ledger.digest; scope_id hashes
`['g6.scope_cell', schema_sha256, language, ast_kind, test_loading, risk, oracle_mask]` via ledger.digest.
Registry/table digests hash their full validated JSON objects; registry_cell_sha256 hashes the exact selected row.
These are canonical JSON digests, never a claim that their content is correct.

## W2b: prompt inventory, per-review control, stop or ask

W2b calls the W2a functions above from the prompt hook, each review and the Stop step. Everything in this section
observes and advises. No calibration artifact is shipped, so no class is admitted: nothing here changes a review's
outcome, enters `DEFECT_CODES`, adds an evidence-stage reason or blocks a stop.

### Prompt inventory (`g6.harness.precoding`)

At the first prompt of a task, and at a later prompt the hook joins to the task before the loop begins, the prompt
hook calls `precoding.at_prompt` before it returns its context. It runs the premortem's own body
(`mission.premortem_body`: no model), then one intent request through `verification_proposer.Proposer.intent`:
the calling client's own model, under that client's consent scope, the task's text only, 45 seconds, no retry, no
test run, counted on the prompt's own allowance (`shared_budget.PROMPT`). The reply is data in a closed schema.
G6 keeps at most 12 requirements, 6 failure hypotheses, 3 alternatives and 3 defeaters for each requirement and 3
questions; anything past a cap is dropped and the inventory says `partial`. With no model, no reply or no time the
inventory is `partial` or `unavailable` and the prompt goes on as it was.

The inventory is one canonical JSON artifact of at most 32 KiB in the session's folder
(`precoding/<its SHA-256>.json`), created once and never opened for writing again. A later inventory of the task
names the one it supersedes, repeats its items first and exactly, and adds what the changed task brings; a
requirement already listed keeps its earliest wording. A requirement's identity is the digest of its kind and its
text without case, spacing or a closing full stop.

Events, written before the context is returned: `requirement_inventory` (the artifact's digest, the count, the
bound checkpoint, `first_edit_observed`), one `intent_requirement` for each item (digests, counts, `source`
`inferred` for a model's item, `duplicate_of_event` for one an earlier inventory listed) and one `plan_risk` for
each new hypothesis. Requirement text, predicates, alternatives and defeaters are in the artifact only.
`first_edit_observed` is true when the session recorded an edit, an earlier inventory of the task saw one, or the
checkpoint the hook just bound is not the unchanged tree's. `first_edit_index`, present only then, counts the
task's inventories written before that edit. `precoding.precoding_count` counts the valid, first-listed
requirements of inventories written with no edit observed.

A proposed predicate is parsed (`ast.parse`, expression mode) and never evaluated; its event field is the digest
of its syntax tree, and one that does not parse makes its item `valid: false`. A proposed module and symbol are
linked (`binding_sha256`) only when the base commit's own file defines that public name exactly once at its top
level. A private, conditional, twice-bound, missing or out-of-repository name, and a bare name with no module,
stay unknown: nothing is matched by name alone.

The context the agent is given is the compact list (at most 1,800 characters), headed as proposed goals. The same
requirements are saved as a premortem proposal, so the Stop review lists them as `model_hypothesis` proposals: it
runs no check for them and they take no part in its outcome. `G6_HINTS=off` keeps the inventory and delivers no
text. `G6_PRECODING=off` turns the whole mechanism off. With the workflow record off there is no session frame and
no inventory.

### Each review (`g6.harness.control`)

`control.reviewing` opens the Stop review's readings with the change's scope cell: language, the kind of
definition the change touches, test loading `unknown` (not yet observed when the review opens), the task's risk
tier and oracle mask 0. `competence_assessed` and `mode_selected` are therefore written before `review_invoked`
and before any check runs. `G6_MODE_ROUTER=off` or `G6_METACOGNITION=off` records the absence identity and the
bounded slow fallback. A slow re-evaluation inside an open review gets the same `Review` and the same meter
(`control.escalation_budget`); no second allowance starts.

Review decision windows start from history captured before initialization, for
direct callers as well as frame callers. An earlier decision remains past work
even when its review never linked it; a decision appended during initialization
still belongs to the current window only when its invocation matches.

Slow or committed snapshots count with `complete=True` or `complete=False`.
Only missing `requests` or `max_seconds`, or non-bool `complete`, makes the
whole record `G6_E_WORKFLOW_RECORD_UNREADABLE`. Counters and ceilings with
invalid types or negative values are unreadable.

`patch_review._reply` calls `control.review_observed` after the outcome and the report are fixed. Where a claim was
given, or at a Stop where the agent said something as it stopped, the assessment gains two additive fields:
`process` (the overclaim reading and the confidence reading) and `reasons_advisory` (at most
`overclaim_unbacked`, `stage: advisory`, `enforced: false`). The overclaim reading uses the detector's fixed
patterns only, on at most 20,000 characters; it is `unbacked` when the text claims readiness and the review did
not end `supported_within_scope` on checks G6 ran. With no text neither field is present and the reply is as it
was. The fields are computed from the review's own facts, so a reply is the same with and without a record.

With a session frame the review also writes `self_view` (point `review`, delivered `none`),
`confidence_assessed`, `overclaim_observed`, one `claim_fingerprint` for each requirement the report states a
status for, and `control_decision` with its `self_view_event`. The decision reads the session state from the
self-view (`control.session_state`); `control.read_state` gives the same values from per-decision reads of the
events. The confidence comes only from the frozen table for the outcome, phase, family and candidate; the shipped
table is empty and no candidate identity is registered, so it is `available: false`, never 0.5, and the intent
contract's field-completeness number is not read. Without an admission the decision is `control_data.advice`:
`advise` or `slow`, `calibrated: false`, no continuation.

Diagnosis (`control.diagnosis`, after the Stop review): hypotheses come from `workflow.diagnose` (at most three are
taken up). A hypothesis whose discriminator's result the review already holds gets no prediction. Otherwise its
competing predictions are recorded first (`diagnose.record_predictions`, in the session's own run, so the
self-view and the delivered summary count them); then, for a failing accepted check with no base-commit run, one confined base run of that check (at most 30 seconds, inside the review's time, once for a
hypothesis) is written as `check_observed` (the hypothesis as the SHA-256 of its 32-character id, the observable
in the registry's spelling) and read by `diagnose.reassess`. A result that does not tell the explanations apart
leaves them `unresolved`. `G6_DIAGNOSIS=off` turns it off.

### Stop or ask (`control.stop_or_ask`, `g6.harness.question_transport`)

`control_data.decision` is `advice` unless the caller holds a passing admission for the `uncertainty` class
(`signal_admission.Admission`, recorded as `signal_calibration` before the decision). An admission measured for
another model family than the session's client is not recorded and admits nothing. The threshold is met exactly
where `advice` says `slow`: a measured confidence under 0.80, a change outside the demonstrated scope, or a
contradiction (an open finding, or a review that found a defect or an integrity problem). An installation with
nothing measured has an unknown scope, which is not "outside". With an admission, where the threshold is not met
the action is `proceed`; where it is met the action is `ask` when a scripted transport is mounted and
`behaviour_question.select` returns a candidate, and `defer` otherwise. `completion_loop.advance` continues the
stop once, as one of the loop's own repairs; the next decision is `cannot_complete` and the stop ends.
The decision's `continuable` input includes blocking and the loop's
remaining repair allowance. At the threshold, no available continuation means `cannot_complete` immediately, with
`extra_continuations: 0`. A Stop decision stays pending under its producing `review_invoked` event id until that step
returns; only that step can consume it. A failed step expires its pending decision and records zero continuations.
A later step that reviewed nothing only expires stale state; it never continues or stops on that decision.
The continuation count is written when the step's reply is known, and is one only for an actual continuation.
`G6_UNCERTAINTY_CONTROL=off` or blocking off continues nothing. G6 never blocks
a stop to deliver the summary: it is delivered only inside a block G6 already makes.

`question_transport` is the scripted-question contract. A custodian mounts a transport in Python
(`question_transport.mount`); none is mounted by any setting, tool or file. A session has three question slots,
counted in its folder: a repeat, a `not_stated` reply, a late reply (over 10 seconds), an error and an unavailable
transport each use one, a continuation resets nothing, and a fourth dispatch records `cap_refused` and sends
nothing. The transport runs on a daemon worker joined only until the 10-second deadline. A timeout records an
`error` with its slot spent and releases the Stop session lock; a late worker reply cannot publish an answer.
If the final ask decision cannot be recorded or the worker cannot start,
`question_dispatch_cancelled` corrects the dispatch with reason `decision_unrecorded` or `worker_not_started`,
respectively; no question is sent or slot spent.
Recovery checks every artifact's attempt owner and ledger identity together; `question_recovery_refused` retains unknown or legacy crash evidence without sending or writing events, and requires the operator to archive the session, reconcile the primary and backups while preserving spent slots, then remove only the reconciled recovery sidecars before retrying.
A refused Stop spends no continuation or repair allowance or `control_decision`. Stop recovery follows
`control.TRANSITIONS` (T1–T19), with eight derived states: CLEAR, PENDING, COMMITTED, CLEANUP_OWED,
UNKNOWN(n), REFUSED, CORRUPT and UNREAD. `control._store` is the only production writer of `control.json`,
including exact-byte rollback, and requires the session lock; an unlocked call raises a programming error.
Before that lock, an exception writes nothing, returns the nonsticky `stop_step_error` with a retry note,
and the next Stop retries; workspace contention returns WAIT. The state read belongs to the locked gate.

Transient recovery I/O or a busy recovery lock returns `question_recovery_unknown`. T9 counts locked gate inventory
attempts that fail before admitting evidence, failures replaying admitted open owned evidence, and failures of
the locked empty cleanup before a new reservation. The third counted failure returns `question_recovery_refused`;
while that fault persists every later Stop also refuses. Busy locks, a returned unread primary and pre-commit
reservation/decision I/O do not increment the count. Every written Stop record retains `recovery_failures` (zero
when none). Only definitive admission/schema refusal, definitively corrupt Stop state or exhaustion of these
bounded retries returns sticky `question_recovery_refused` with the operator step.

| Transition | Fault site | Recovery failure count |
|---|---|---|
| T1/T2 | Before the session lock / workspace contention | No write |
| T3 | Unread Stop state | Separate capped read-retry record; original bytes unchanged |
| T8 | Busy recovery lock, returned primary_error, other transient outside an attempted recovery | Unchanged |
| T9 | Locked gate inventory admission, owned evidence replay, or empty cleanup before reservation | Increment once per failed Stop, refuse at three |
| T15 | Unconfirmed reservation/decision and its rollback | Unchanged; definitive RecoveryRefused still refuses |

The unchanged primary retains its generation. A continuation requires a stored decision receipt and native ledger
readback; a missing receipt restores the staged counters and returns unknown with no spend. Every bookkeeping
exception after commitment preserves CONTINUE and retries only cleanup. Unrelated review errors return the
nonsticky `stop_step_error` without recovery writes. Unreadable Stop state remains byte-identical with unknown
and a separate `control.json.read-retry` count capped at three until readable; read exhaustion proves no corruption.
Evidence reads are limited to 1 MiB and 64 nesting levels before JSON parsing, with primary cap failures retaining
the `cap_refused` audit. BaseException retains its propagation and commit-boundary semantics.

The worker records `question_received` before terminal cleanup, then durably records `owed_answer` in the existing
single owned `question_slots.json.state` recovery record before reading the primary to merge the checkpoint.
Its retained start intent carries the answer payload before that owed-record write. Replay consumes the intent
only after the owed record is durable; a transient copy failure retains the intent and is uncounted (Q4).
A missing live `.state` is unknown and is never recreated from the in-memory mirror. An unreadable intent returns
unknown without writing question evidence. Only replay of a readable, admitted started intent without an owed
answer may settle its own dispatch receipt from the ledger; a ledger read or owed-copy fault retains the intent,
returns unknown with a retry step, and is uncounted (Q4). The intent and receipt are caches that can only promote
debt into `.state`, the sole carrier of record. There is no new sidecar. `merge_owed_answer` alone delivers debt,
restoring a newer failed reservation first, preserving a newer pending answer, and removing the owed field only
after successful publication or finding the id already pending or delivered. The primary's `delivered` list keeps
at most three answer ids, published atomically with consumption or replacement of pending. A retried
`answer_checkpoint` uses the answer id as its ledger occurrence identity. Recovery rewrites
carry the field forward. Every path clearing `cleanup_error` first merges the owed answer, before the next review's
checkpoint read or decision staging. Staging carries `cleanup_error` forward rather than dropping it.
A refused gate first promotes intent/receipt debt into `.state`, then merges it, retaining refusal and spend;
a failed promotion or merge preserves the debt copies. Before removing recovery sidecars, the operator must
preserve every owed answer by merging it into the primary or keeping its debt record, and must keep the primary
and its delivered ids. If both owed writes fail on a boundary without a readable ledger, delivery remains owed
as a release limit: the next Stop reports unknown with a recovery step and retains the intent.

A gate preserves the exact review `text` and `note`, including ALREADY_ENDED, ALREADY_READ and NOTHING_CHANGED.
`Step.gate` carries its separate explanation; the hook appends it after the report. MCP exposes the additive
`gate_note` beside the unchanged review report and note. The top-level code belongs to what decided the reply:
when a gate stops the step its code wins, with the review report retained; otherwise the review code stays and
any gate note is informational.
`reconciled`: a refused status was cleared with no remaining evidence.
`expired`: a pending decision lapsed before a step of its own review acted on it (its step ended, a newer review replaced it, or a step from another review found it).
`consumed`: a later step of the same review took up a pending decision, continuing it or closing it because it could not be continued, so it can't be used again.
`question_dispatched` is written before the send, `question_received` after it, and `answer_checkpoint`
at the next review with the checkpoints before the question and after the answer. `ask_selected` sends the
question that `behaviour_question.select` picks, the same selection `g6_confirm_behaviour` uses, as plain text. An
admitted Stop ask carries the current review's differential instances and owned probe activities into that selection.
No selectable candidate means a recorded `defer`, no dispatch and no question slot spent; no fallback question or
competing outcomes are invented. The one-step continuation still lets the author supply what is missing. The
pre-answer checkpoint is a fresh tree reading when asking, and the post-answer checkpoint is a fresh tree reading at
the first review after the answer. The asking Stop's own `resumed` binding is never used as the post-answer reading. An
answer is inert bytes kept under their own digest: it is never a person's confirmation, never an expectation the
review enforces, and nothing reaches the question store or a learning store from it. No path here opens a dialog.

### The trained route (`g6.harness.trained_route`, part 2)

A review's mode can come from a frozen routing policy in place of the cold rule. A host mounts the policy file in
Python (`trained_route.source`); none is shipped or mounted by any setting, tool or file, so by default the cold rule
routes every review and nothing is read. `G6_LEARNED_ROUTER=off` reads nothing. The file is read once a review, at most
1 MiB within one second, as strict JSON with every key exact (`version` 1, `objective`, `schema_sha256`,
`candidate_sha256`, `family`, `dataset_sha256`, `policy_version`, `trials`, and per feature cell its variants, each a
`variant_sha256`, a mode, an `eligible` flag and a frozen cost).

The policy routes a review only when all of these hold: the host's `mode_policy` admission passes for the session's
model family and names the SHA-256 of this policy's bytes and its dataset (recorded as `signal_calibration` first); the
policy's feature schema, candidate identity and family are this review's; the cell's competence is measured (a novel
cell keeps the cold rule, which routes it slow); and the policy holds an eligible variant for the cell. Then the review
takes the cheapest eligible variant; equal costs take fast, then the lower variant digest. `routing_policy` is written
(`used`; `rejected` when not admitted or stale; `admitted` when admitted but not applicable), then `mode_selected` with
`router_kind: trained`, the policy's digest and `choice_reason: measured_cost`, before `review_invoked`. In every other
case the cold rule's `mode_selected` is written as before. Record, then act: the trained route takes effect only after
BOTH writes return a successful stored result. A `signal_calibration` write that fails or is refused means
`not_admitted`; a `routing_policy` write that fails or is refused means `not_recorded`; either way the cold rule routes.
The deadline is checked again after decoding and after validation; late work never routes (`deadline`). With a policy
mounted, the reply's assessment gains `mode_route`: the router (`trained` or `cold_rule`), the mode, and why
(`measured_cost`, `off`, `missing`, `unreadable`, `invalid`, `deadline`, `not_admitted`, `stale`, `novel_cell`,
`not_in_policy`, `no_eligible_variant`, `not_recorded`).

The mode only chooses the review's existing fast or slow allowance: no check is waived and no cap is raised. Nothing
is fitted here, no model is called, and a used policy is no evidence that its route was right for this change.

### Stated limits of W2b

A model-proposed criterion is a proposed goal: it is not the person's requirement, not an oracle and not evidence
that a patch is right. "Before coding" rests on the session's own chronology (recorded edits and the bound
checkpoint); an edit the session did not observe is not seen. The agent's private reasoning is not observed; only
the prompt, the tree, G6's runs and the closing text are. The pause rule (stop or ask on low confidence, an
unmeasured cell or a contradiction) is advice until a class is calibrated and admitted; no calibration artifact
is shipped and none is invented. Asking is not available until a custodian mounts a transport; by default every
dispatch records `unavailable`. The lexical measures of question and answer text (F9, F11(g), F13) need the raw
question, answer and offset artifacts, which stay with the custodian: G6 keeps digests, counts and the answer's
bytes only. `mode_selected` does not yet carry a `self_view_event`. The reply's `process.confidence` is read
without the session's phase and family, so it is the same with and without a record; the event's reading uses
both. The discriminator's default runner needs a confined copy of the base commit; where the machine cannot
confine one, nothing is observed and the predictions stay open. The first prompt of a task waits for one model
request (at most 45 seconds) when a model is configured; `G6_PRECODING=off` removes it.
