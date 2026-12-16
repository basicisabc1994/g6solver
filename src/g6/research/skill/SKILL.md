---
name: g6-research
description: Use when you want a research analysis, not a product decision - evaluate claims against a hash-chained evidence ledger with ECHA's claim rule, check that ledger, read an issuer certificate's audit view, screen a mission graph before it runs or replay it over recorded values, or validate a candidate guard on independent controls.
---

# G6 research

The research programmes behind G6 (ECHA, the mission bridge, AHI) as one component. Each op is a thin adapter over
one research function. Every answer is labelled `research` and is `qualified-draft` at most: the issuer
(`evidence`) alone decides a requirement's status, and nothing here promotes anything. Calling the component is the
opt-in for that call, so no research flag is needed; a direct Python import keeps its flag.

## When to use it

- A ledger of evidence and claim records: check the hash chain and every reference (`echa_verify_ledger`), then run
  the claim rule on each claim (`echa_evaluate_claims`).
- An issuer certificate: see each status as the issuer gave it and where each record is (`echa_certificate_view`).
- A mission graph before anything runs: type mismatches, missing prerequisites, low authority, unapproved egress,
  budget overruns (`mission_validate`); where it stops over recorded values (`mission_replay`).
- A candidate guard: run it on independently authored negative and positive controls (`ahi_validate_locally`).

## When not to use it

- Deciding whether a requirement holds: the issuer (`evidence`) decides; this view never overrides it.
- Promoting an adaptation: there is no promotion op; promotion stays behind core's adaptation gate.
- Running a mission: the replay runs no operation, and a clean screen does not show the mission would work.

## Ops

- `echa_example`: ECHA's synthetic worked example: one supported claim, one inconclusive claim, and the ledger as
  JSON lines (`ledger_jsonl`) to feed the other ECHA ops.
- `echa_verify_ledger`: the ledger check on `ledger_jsonl`; `expect_head` is a head you kept elsewhere.
- `echa_evaluate_claims`: the claim rule on each claim (`claim_ids`, or all).
- `echa_certificate_view`: the audit view of `certificate` for `artifact_sha256`, with the issuer's `ledger_jsonl`.
- `mission_validate`: the pre-run screen of `mission` (or `fixture`: `medico_legal`, `engineering`, `coding`) against
  `catalogue`.
- `mission_replay`: the replay of `mission` or `fixture` over `inputs`, `decisions` and `recorded`.
- `ahi_validate_locally`: `proposal` and `controls`, with `guard`, a list of conditions `{field, op, value}` (`op`
  is `equals`, `in` or `contains`); the guard flags a case when any condition holds.

## Alone and composed

Alone through `g6_invoke` (component `research`) or `g6.invoke("research", op, params)`. Composed: feed
`echa_example`'s `ledger_jsonl` to `echa_verify_ledger` and `echa_evaluate_claims`; read an `evidence` certificate
with `echa_certificate_view`.

## Failure modes it catches

- `overstated_verification`: the claim rule says when evidence does not support a claim.
- `tampered_audit_record`: an edited, removed, added or reordered ledger entry is found.
- `plan_fails_midway`: the mission screen finds missing prerequisites and authority before anything runs.
- `unchecked_self_change`: a candidate guard must pass independently authored controls.

## Blind spots

- `overstated_certainty`: a clean mission screen or a supported claim is research output on the records given; it is
  not evidence the issuer counts.
- A ledger cut at its tail still reads as consistent unless you give `expect_head`.
- The guard grammar is small: three comparisons on one value each.

## What it needs

Nothing outside G6: pure computation. Ledger text is checked in a scratch file under `G6_HOME`, removed before the
op answers.

## Examples

```g6-example op=echa_example
{}
```

The reply is `qualified-draft` with `G6_E_RESEARCH_ONLY`: `claims` gives `supported` and `inconclusive`.

```g6-example op=mission_validate
{"fixture": "coding"}
```

`findings` is empty: the coding mission passes the screen against its own catalogue.

## The four open problems

- **Learning signals**: Not yet: it writes nothing. Each blocked answer carries its code and the problems found.
- **Evaluators the model cannot influence**: the claim rule, the ledger check and the screen are fixed code with no
  model call.
- **Transfer by failure mode**: Not yet: measured only on synthetic fixtures.
- **Enough held-out cases**: Not yet: nothing measures how often a broken ledger or mission reaches it.
