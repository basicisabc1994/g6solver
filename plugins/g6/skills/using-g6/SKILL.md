---
name: using-g6
description: Use when finishing a Python coding task (review the patch with G6 before saying it is done), constructing AI applications from checkable components, investigating repeated failures, testing redesign hypotheses, or reviewing claims and risky actions against evidence.
---

# Using G6

Treat improved performance as a hypothesis. The evaluator, authorization rules and promotion gate remain outside
the candidate's writable scope.

Reach for G6 before finishing a Python task, when constructing AI applications from checkable components,
investigating repeated failures, testing redesign hypotheses, or reviewing claims and risky actions against evidence.
Open only the detail needed for the route you take.

You drive G6: your reasoning, its checks, limits and record. `g6_agentic_run` is a narrow recovery step, not the way
you use G6.

Adapt, never weaken. A failure, refusal, false alarm or reproduced defect is a stressor G6 learns from:
- record it with `g6_failure_record` (learn);
- or let the loop (improve) or `metaharness_*` (fit) propose a harness change.

G6 diagnoses its own failures. Each refusal carries a code and a repair step. `metaharness_diagnose` names a
repeated failure's cause and remedies. Improvement follows Goldratt's Theory of Constraints: find the bottleneck,
exploit it, subordinate the rest, elevate it, and repeat, because the bottleneck moves.

A change gains authority only through a held-out gate and the person. Never lower a gate, edit a judge or held-out
data, or treat G6's reading of itself as evidence.

A tool named here that your server does not list is absent: say so, use `g6_find`, and do not call it again.

When a G6 reply carries `repair`, follow its step; if `by` is person, tell the person and stop.

## Routes

- **select.** Unsure which step fits or repairing a refused call: `g6_select`; [read selection and repair steps](references/find.md).
- **question.** Task leaves behaviour undecided: `g6_confirm_behaviour`; [read before asking](references/question.md).
- **mission.** A standard of done, fixed before the work and confirmed by the person: `g6_premortem`, then the `g6_mission_*` tools (`references/lifecycle.md`). [Read the mission steps](references/mission.md).
- **consent.** G6 uses the calling Claude Code / Codex sign-in by default for tool-less completions; `G6_LLM_PROVIDER=none` opts out; a different provider asks first. Sharing or withdrawing sources: `g6_cloud_grant`, `g6_cloud_revoke`, `g6_cloud_grants`, `g6_disclosures`; [read the consent rules](references/consent.md).
- **context.** Index or cite the person's documents: `g6_knowledge_add`, `g6_knowledge_search`, `g6_knowledge_context`; [read context admission and replies](references/context.md).
- **improve.** Self-improvement on a folder: `g6_improve_enrol`, `g6_improve_start`, `g6_improve_resume`, `g6_improve_demote`, `g6_improve_status`, `g6_improve_stop`; [read before enrolling or running](references/improve.md).
- **rules.** Derive answers from facts: `datalog`, `prolog`, `graph_reasoning` through `g6_invoke`; [read engine selection and sessions](references/rules.md).
- **abstraction.** Only where the person registered the separate server, `python -P -m g6.abstraction.server`: its tools search a design space for abstractions that hold up (`references/abstraction.md`). [Read its tool order](references/abstraction.md).
- **workflow.** Local review record, on by default, off when `G6_WORKFLOW_RECORD=off` is set where the server is registered: `g6_workflow_export`, `g6_workflow_correct`, `g6_workflow_delete`, `g6_suggestion_decide`, `g6_feedback`; [read record controls](references/workflow.md).
- **learn.** To report a failure, inspect learned checking methods or ask G6 to adapt itself, read `references/learning.md`. Authority is measured and can be withdrawn; a detector's silence never passes a requirement. [Read the learning steps](references/learning.md).
- **review.** Deliver a Python task: `g6_review_patch`, `metaharness_job`, `g6_review_until_clean`; [read review, repair and proposed checks](references/deliver.md), [each lifecycle step](references/lifecycle.md), and [template bindings and instances](references/templates.md). A review's change map is a lead to check, never evidence or a decision.
- **discover.** Read `g6_allowances` before optional fan-out; `g6_help`, `g6_find`, `g6_describe`, `g6_components`, `g6_invoke`; [read discovery and withheld replies](references/find.md); for `g6_agentic_run`, [read substitution admission and labels](references/override.md).
- **compose.** Connect data-only stages with `g6_compose`; [read field mappings and assurance limits](references/compose.md).
- **fit.** Fit a declared application: `metaharness_start`, `metaharness_confirm`, `metaharness_diagnose`, `metaharness_propose_code`, `metaharness_evaluate_start`, `metaharness_job`, `metaharness_decide`, `metaharness_approve`, `metaharness_run`, `metaharness_inspect`; [read fitting and approval](references/fit.md).

## Read and ask

If host permission is missing, tell the person and stop; never change permissions yourself.
Never call a patch `verified`, and never merge for the person.
Only the person answers; you never answer for them. Never grant for the person.
Never write workflow record files or answer their dialogs for the person.

Preserve `verified`, `qualified-draft` and `blocked-escalated` exactly as returned; `verified` covers only the named
artifact and check scope. Report the warning card and recovery; never turn a refusal into a success.
Ask the person when permissions, task meaning or evidence are missing. Local settings assume a trusted host;
unrestricted same-user shell access defeats that separation.
Patch review and the completion loop need an operating-system boundary: Linux with bubblewrap, or Windows after
the one-time access grant; on macOS they refuse. On `G6_E_ISOLATION_UNAVAILABLE`, tell the person and stop.
On Windows, a check that runs git can fail inside the boundary until the person runs the grants `g6 doctor` prints:
tell the person, never run a grant yourself, and do not rewrite a correct patch.
Superpowers lifecycle skills are optional companions, not prerequisites for using G6.
Bundled `langextract-usage` is Google's guide to the `langextract` library; G6's extraction guidance is in `g6-ctx-langextract`.

Loop: in Claude Code with G6's plugin, its Stop hook runs the review-until-clean loop when you finish; elsewhere,
call `g6_review_until_clean` (`references/lifecycle.md`).
Scouts run only when the person names the calling client's provider in their key file:
`G6_LLM_PROVIDER=claude_code` for Claude Code or `G6_LLM_PROVIDER=codex` for Codex; own-provider scouts ask no dialog.
The default critic from the other family needs one yes per repository: the prompt hint names a `review:<repository hash>` source for
`g6_cloud_grant`. Its client dialog lists the provider, review purpose, repository files, current/future task texts
and G6-built model inputs. Only the person answers. The consent store remembers this repository/purpose grant;
later reviews ask nothing, and a new repository asks once. Unknown or unrelated unshared carried sources still
refuse the send. A no withdraws every earlier grant to that provider. The report explains how to turn review on.
Reproduced defects return to the agent within the repair limit. Notes and unestablished checks never block.
The person's key-file `G6_LOOP_BLOCK=off` disables blocking and is named in the report.
