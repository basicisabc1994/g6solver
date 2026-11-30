# W2a control data and self-view contract

These functions observe supplied facts. They make zero model requests, use no network, execute no checks,
and change no review outcome. The only write adapters call `EventBoundary.write` exactly once and return its
`WriteResult`. Hooks, artifact persistence, delivery switches, enforcement and continuation budgets belong to W2b.
The four outcomes and three reliability states are unchanged.

## Frozen tables and scope

`control_data.feature_cell(language, ast_kind, test_loading, risk, oracle_mask)` returns `(scope_id, schema_sha256)`.
Languages are `python,other`; AST kinds `function,method,module,mixed`; test loading `yes,no,unknown`; risk
`low,medium,high,unknown`. Oracle mask is an unsigned safe integer, with bit assignment supplied by the caller's
oracle inventory. Invalid feature values raise `ValueError('invalid_feature')`; they are never hashed as text.
`risk(text)` calls only the shared `risk_signals.classify(text)` interface, maps R0 to low, R1 to medium, R2/R3
to high, and makes errors/unknown tiers unknown. No classifier reason text enters these observations.

`read_registry(path=None)` and `read_confidence_table(path=None)` read local JSON without writing. Defaults live
beside this module in `data/`. Each read is capped at 1 MiB, checks a one-second deadline, rejects duplicate JSON
keys/nonfinite constants, and returns `None` on any error. Schema validation happens in the consuming pure function.
There is no cache or session learning. Like any synchronous read, a blocked OS read cannot be preempted here.

Frozen scope registry shape (all keys exact):

```json
{"version":1,"schema_sha256":"<feature schema digest>","cells":[
  {"scope_id":"<feature cell digest>","schema_sha256":"<feature schema digest>","n":20,"correct":18}
]}
```

`competence(cell, registry)` uses exactly one matching row, n >= 20, and correct/n >= 0.80; it never pools.
Missing, empty, stale or malformed registries yield `outside_scope='unknown', n=0`; a demonstrated matching row
yields a boolean. A missing row in a nonempty current registry is unseen. Low n and below-threshold rows are
outside measured scope. The caller must supply a registry bound to its current runner/candidate/family/phase:
the specified two-argument interface has no independent context identity to compare. This part does not certify
that caller binding. Both tables ship empty, so no measured competence is claimed at installation.

The existing `competence_assessed.outside_scope` field is boolean and cannot be tightened or widened. Its writer
encodes unknown as `outside_scope=false` with `reason=unknown` or `version_mismatch`; readers must inspect reason
before interpreting the boolean. Unknown/novel competence routes slow through novelty `unknown`/`unseen`.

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
otherwise fast. Fixed reason priority is risk, novelty, contradiction, fallback. No clock or history is read.
`advice(confidence, outside_scope, contradiction)` returns only slow or advise, threshold 0.80, calibrated false,
zero extra continuations. A measured confidence below threshold, outside_scope true or a contradiction requests
slow. Other cases record advice. W2b adds event references, class admission and any ask/defer behavior.

`write_competence`, `write_mode`, `write_confidence` emit the registered rows. Mode always uses cold_rule.
An optional mode self_view_event is included only if it already exists as self_view in the boundary's task/run
and session. Unknown/foreign references are omitted without changing the mode; the typed writer records absence.

## Self-view

`self_view.self_view(events, history=empty, *, clock)` accepts a materialized sequence from
`record.events(task=..., run=...)`, preselected by its caller to one coding session. It rejects mixed explicit
session ids or projects. It reads the newest at most 2,000 events. Under lead ruling W2A-P (2026-11-30),
"this session's typed events" includes version-1 typed observations plus the workflow record's existing
`prediction` and `hypothesis_reassessed` kinds, with the schemas `diagnose.py` writes. No other legacy kind
is added to the reading rule; no registry row or existing writer changes. The existing direct-id
`check_observed` path is accepted for the hypothesis join described below.
History is called with the repository's project digest, read-only; prior-session outcomes cannot inflate this
session's execution counts or affect bytes. No referenced artifact is opened. Callbacks must be nonblocking.

The deadline covers event selection/processing and reduction; hits yield partial with bounds `events` and/or
`time`. Exceptions yield unavailable with no exception text, and never escape. Host interruption keeps normal
Python semantics. A synchronous function cannot interrupt a clock/history callback or OS operation that never
returns; a literal wall-time guarantee for arbitrary callbacks is not established. No worker/thread is started.

The returned frozen dataclasses contain only closed literals, counts, digest tuples or explicit unknown `None`.
Requirements use the newest inventory and its bound requirement ids. Execution links must name an earlier
executed check with matching identity. Positive admitted patch passes establish requirements; admitted findings
remain open until a later patch-side pass of that check. A base-side pass cannot repair a patch finding.
Retained execution links must join an earlier retrieval and executed check with matching check digests.
Repeated-unchanged count is the newest recorded loop repeats value; missing loop observation stays unknown.
The latest complete session budget uses the maximum used/cap ratio: >= 1 exhausted, >= 0.80 low, otherwise ample.
Missing/incomplete meters are unknown, including an incomplete latest snapshot after an earlier complete one.
Missing inventories produce partial and a closed not_observed list. Absence of a record is never a zero.

Only the closed fields `hypothesis`, `explanation`, `rule`, `observable`, `expected`, `result` and `standing`
are read from those two kinds. A hypothesis id is 32 lowercase hex characters. Prediction rule, explanation,
expected result and observable must match `diagnose.RULES`; reassessment result must be one of
`retained,revised,retired,unresolved`, and standing, when present, must be a code those rules can write.
Missing required fields or a value outside these literals makes that event unreadable: it is not counted or
traced, status is partial, and predictions/hypotheses are named in not_observed. Readable rows still contribute
their counts. No field value is copied into the view or summary; only counts and event ids leave the reducer.

The prediction and hypothesis fields stay unknown, with both inventories not observed, until at least one
readable prediction or reassessment exists for the session's task and run. An isolated readable reassessment
observes the inventories but contributes no hypothesis without a recorded prediction. Per hypothesis id with
at least one readable prediction:

- made counts hypotheses, rather than explanation rows. The first recorded prediction is the rule's own
  explanation, following `diagnose.reassess`.
- checked counts latest recorded reassessment results retained, revised or retired.
- failed counts latest recorded results revised or retired.
- failed_not_rechecked contains the first prediction event id for each failed hypothesis with no later
  check_observed for that hypothesis and the same observable. It contains at most 50 event ids in first-prediction
  order; failed remains the full count over the bounded input. A later recheck clears this list entry without
  inventing a newer reassessment or changing the recorded failed count.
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

`write(boundary, view, *, point, delivered, summary)` emits one self_view event. No-delivery or unavailable views
have delivered none, summary_chars 0 and no summary digest. A delivered summary must exactly match the fixed
template; its digest is SHA-256 of UTF-8 summary bytes, and chars is the character count. This writer does not
store the summary artifact or assert delivery happened; W2b supplies that observation and owns artifact custody.

## Stated limits

A measured-support boundary is not out-of-distribution detection. An unmeasured cell has no confidence;
emission is not calibration. The cold rule is not a trained router. G6 cannot show the agent read or used the
summary. Absence of a record is never a zero. The registry and confidence table ship empty. No current task's
truth is consulted and no weight, threshold, ordering or template learns from this view.

Digest preimages: schema_sha256 hashes FEATURE_SCHEMA via ledger.digest; scope_id hashes
`['g6.scope_cell', schema_sha256, language, ast_kind, test_loading, risk, oracle_mask]` via ledger.digest.
Registry/table digests hash their full validated JSON objects; registry_cell_sha256 hashes the exact selected row.
These are canonical JSON digests, never a claim that their content is correct.
