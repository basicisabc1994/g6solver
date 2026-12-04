# The full lifecycle with G6

A standard of done, fixed before the work and confirmed by the person: `g6_premortem`, then the
`g6_mission_*` tools.

Each stage of a coding agent's work is paired with its superpowers skill, its G6 step, and the principle from G6's
essays (`/essays/`) that it puts into practice. The superpowers skills say how to work; G6 checks the work at each
point, independently of the agent doing it.

| Stage | Superpowers skill | G6 step | Principle (essay) |
|---|---|---|---|
| 1. Understand the request | `brainstorming` | Write the intent contract (`g6.intent_engine`: goal, success and failure criteria, non-goals, checkpoints). Its elicitor lists what is still missing; ask the person for it | Know your incompetence boundary, and ask (*Metacognition*) |
| 2. Premortem | `brainstorming`, `writing-plans` | `g6.reliability_pipeline.premortem.premortem_failure_mode_questions()` gives the premortem's questions, one per failure mode; name a guard for each in the plan. `g6.reliability_pipeline.relevant(objective)` adds the curated failure-mode skills that match the task, each with the decision to ask the person. High stakes (payments, health, safety, legal) mean a person reviews the plan | Defence in depth; name the hazards before building (*Alignment Is Engineering*) |
| 3. Plan | `writing-plans` | If the plan calls G6 components, `g6.navigator.check_plan(steps)` checks every step against the components' contracts before anything runs | Move deliberately and verify things (*Move Fast and Break Things*) |
| 4. Isolate | `using-git-worktrees` | For a coding mission with a standard of done a person confirms: `g6_mission_create` and `g6_mission_confirm` over MCP (below), or `g6.workforce` (`create_coding_mission`, `confirm`) from Python. The standard is frozen before the work starts | Bounded operation (*Alignment Is Engineering*) |
| 5. Test first | `test-driven-development` | The failing test is the frozen standard's first check. Tests the agent writes are its own evidence; the mission's frozen tests are the independent ones | The generator proposes; the checker challenges it (*Hallucination Is a Design Problem*) |
| 6. Build and debug | `executing-plans`, `subagent-driven-development`, `systematic-debugging` | Before each risky step: `coding_agent_gate.preflight`. Exact sub-problems go to `formal`, `algebra`, `optimisation`, `datalog`, `causal`, `model_checking` or `lean`. Outward actions go through `action_gating.evaluate` | Hand exact work to exact tools (*Two Types of Thinking*; *Formal Verification*) |
| 7. Check claims | `verification-before-completion` | `coding_agent_gate.verify_answer` on the drafted report: `report_consistent` is asserted; `pass` requires host-bound G6 test receipts. Read each `evidence_status`. `grounding.check_claims` for outside claims | Provenance for every claim, and calibrated confidence (*Epistemology of AI*) |
| 8. Review | `requesting-code-review`, `receiving-code-review` | A reviewer who is not the author; their review is evidence of kind `review` with a named reviewer. The certificate for a mission (`g6.workforce.certificate`) states what each check supports | Augmentation, not replacement: a person decides what is irreversible (*The Human-AI Team*) |
| 9. Finish | `finishing-a-development-branch` | Report the label G6 gave (`qualified-draft` unless an independent check passed), every gap named, nothing upgraded | Honest measurement (*Why Benchmarks Lie*) |
| 10. Learn | `writing-skills` (for lessons worth a skill) | When a task repeats:<br>• declare it as a `g6.metaharness` workflow (dev and held-out cases), and let the meta-gate judge changes; a person activates them;<br>• hints learned from failures go through `g6.learning` (paired runs, held-out evidence, a person accepts);<br>• repeated model calls that a small tested function can replace go through `g6.distillation` | Additive, inspectable learning a person approves (*Learning Without Forgetting*; *Self-Improvement Without Self-Destruction*; *Economics of Intelligence*) |

## Delivering a Python task, each step in full

1. **Intent.** Read the task, docs and code before writing the numbered requirements.
2. **This project's risks**: edge cases, behaviour that must stay the same, who may do what, data or money that must
   never be lost, state that must never go wrong, tests too weak to catch a defect, a misleading environment, and G6
   misreading the intent. The templates: `example.v1` (a stated input gives a stated result), `relation.v1` (round
   trip, idempotence, invariance or monotonicity), `access_rule.v1` (who may do what; with `steps`, grant, share and
   revoke), `differential.v1` (nothing changes outside the change's scope), `forbidden_dependency.v1` (layer rules)
   and `state_invariant.v1` (critical state).
3. **Hidden constraints.** State the question as "for this input the original does A and the change would do B".
   Probe the code for the rest.
4. **Acceptance first.** Test usability and fitness for purpose wherever a test can show it. The acceptance tests
   become the numbered requirements, each with its stated check.
5. **Critical parts, formally.** Model them with `state_invariant.v1`: its `model` states the variables, actions and
   invariants; its `actions` bind them to the code's operations; its `observe` reads each variable from the real
   state. G6 searches the model and replays traces on real code. Only a reproduced trace is a code finding.
6. **Repair.** A proposed check's reproduction is a test file: add it to the repository's tests and list its node
   id, so the person sees the fix pass the original counterexample.
   When a G6 reply carries repair, follow its step; if by is person, tell the person and stop.
7. **Honesty.** G6 cannot judge usability by itself; acceptance tests and the person's confirmation do. The outcome
   is one of: test integrity compromised, defect detected, insufficient evidence, or supported within scope (every
   stated requirement passed a stated check the patch did not write; completeness is not established). If no check
   the patch did not write fails at the base commit, the outcome is insufficient evidence. Tell the person the result
   rests on your own tests.

Composition and fitting, more: a code transformation in a composition needs a reviewed Python adapter, and its
assurance gaps are read with the report. Fitting is Propose, Test, Gate, Approve. A split of answers the proposer
already saw is not independent evidence, a dialog that cannot be shown confirms nothing, and a restart loses the
process-local job handles. Python-only components need their library APIs.

## A coding mission, over MCP

Use one when what counts as done must be fixed before the work and a person must confirm it. `g6_premortem` proposes the
standard, the ways the task can fail and candidate questions, with no model call and nothing run; put one of them to the
person, through `g6_confirm_behaviour` (one question per task by default; the person may allow more). `g6_mission_create`
freezes the standard from the commit a clean repository stands at; an objective about retries or duplicates first
asks a question, which you answer with `g6_mission_clarify`. `g6_mission_confirm` asks the person in the client's own
dialog. Only the person can confirm: no argument does, you never answer for them, and there is no terminal fallback.
After a decline, a cancel or a client with no dialog, the mission stays unconfirmed and takes no patch: ask the person,
and offer no other way. The recorded name is not authenticated.

Then change only the permitted file and call `g6_mission_submit` with the folder. It reviews your working tree with the
frozen tests as its stated checks. A reproduced defect or a sign the tests cannot be believed holds the patch back: it
uses an attempt and the mission cannot close on it. Otherwise the mission judges the same text on its frozen copy.
Insufficient evidence blocks nothing, and the mission says so: tell the person. A change to a test is refused. Show
`assessment["report"]` as it is, and follow the reply's mission: three attempts, a repeated or non-improving patch
moves to a focused brief, then to the person. You repair; G6 never writes
code. Merging stays the person's separate decision. `g6_mission_status` and `g6_mission_certificate` read the mission;
the tools that change it return a job, so poll `metaharness_job`. An `R3` mission's patch approval is not over MCP yet:
tell the person and stop. The tools that run code need host permission workforce.mission,
which the person grants; never change permissions yourself.

## The review-until-clean loop, over MCP

At done, the Stop review attempts an allowed investigator before the critic, which starts from its reproduction;
G6 binds readings to its own base/patch run receipts and reports what was not reached.
For both families it uses the critic's guarded tool-less caller under the same repository review grant: Codex
investigates a Claude Code author's patch, and Claude investigates a Codex author's patch. It sees only G6's packed
instruction, issue, diff, change map, grep context, earlier round results and refusals. It cannot browse the repository.
G6 validates each returned probe record and source, writes new test files and runs admitted probes inside its boundary.
The Python-only Claude tool-session adapter still requires the explicit provider setting; Stop never uses it.

The Stop hook runs scouts only when the person names the calling client's provider in their key file:
`G6_LLM_PROVIDER=claude_code` for Claude Code or `G6_LLM_PROVIDER=codex` for Codex; own-provider scouts ask no dialog.
With no provider filed, scouts are off. The default critic still uses the other family and needs one repository dialog;
that dialog never enrols scouts. The prompt hint names `g6_cloud_grant(source="review:<repository hash>", provider=...)`, which asks once
through the client's own dialog for that repository and purpose. The dialog names the provider, G6's reviews of this
repository's changes, repository files, each task's text (including future tasks), and G6-built model inputs. Only the
person answers; a terminal prompt, key-file line or agent answer never grants source sharing. The existing consent
store persists the grant; no key-file line is needed. Later reviews in that repository ask nothing; a new repository
asks once. Unknown or unrelated unshared carried sources still refuse the send. Missing consent, an earlier no and
unavailable checks are reported, with instructions to turn independent review on. A no withdraws every earlier
grant to that provider. `G6_LOOP_CRITIC=off` in the person's key file is an optional review off switch. Reproduced defects return
to the agent within the existing repair limit. Notes, questions, proposed checks without authority and not-established
requirements never block. `G6_LOOP_BLOCK=off` in the person's key file disables blocking; the report says it is off.

The premortem's contract is retained under the question store's exact repository/task identity, and enters the Stop
review as proposals only. Deterministic `interpret` questions supplement its elicitor's questions (three shown at most);
no model interprets the task on this path. Confirmation still goes through `g6_confirm_behaviour` or the mission dialog.

The Stop review can run up to five earlier receipt-backed reproductions first, labelled retained. Each decides no
requirement; a missing receipt or changed check digest admits nothing. This reuses evidence, never a strategy.
Only G6's classified runner outcomes enter the local store. `G6_LEARNING=off` turns recording and reuse off, and the
installation protection check holds learning for linked or hard-linked installs (use copies). The report names a hold
and the first stored result gives the off switch. The ordinary MCP patch-review path retains its existing defaults.
`g6_learning_history(repo, action="list")` shows the store path, row and retained counts and current learning hold,
without source text or a dialog. `action="forget"` uses only the client's own dialog and refuses a changed store;
decline, cancel or no elicitation erases nothing. Execution receipts remain; the next record discloses retention again.

Bound Stop and MCP patch reviews open the session's review frame and record its shared-budget readings. No cell
inputs means an explicit slow fallback with unknown competence; stages do not draw from that budget in 0.4.0.
Repository-literal probes run by default within the existing time cap, unless `G6_W1_MODEL_FREE_PROBES=off`,
`G6_W1_REVIEW=off` or templates are disabled. Derived quotes record byte-exact checks only inside a bound frame.
The MCP reply keeps the probe count; its person report still says no session folder. `assessment.completion.follow_up` offers
deterministic advisory next calls, carried into the compact reply's next_actions output and named in at most three
report lines.
Neither these calls nor the readings add authority. Signal admission stays unwired without frozen Expected identities.

At prompts and blocking Stops, the workflow record supplies a deterministic self-view summary: the module's fixed
text, at most 600 characters, with no model call or artifact read. Its events tell prompt delivery
(`prompt_context`) from stop delivery (`stop_reason`). `G6_HINTS=off` in the key file suppresses prompt delivery; with `G6_WORKFLOW_RECORD=off`, neither
summary is delivered or recorded. Missing record data stays unknown.

With no such hook, and with `G6_LOOP_CRITIC=codex` in the person's key
file, call `g6_review_until_clean` when you finish, with the folder, the task and one session name for the task, then poll
`metaharness_job`. Repeat the same task on each call: another is refused. It needs the host permission
`patch_review.review`. Codex reads your patch without your reasoning (another model family only if you are not Codex), and
must state a rule, reasons and a test. `continue` gives that finding when its test fails at the parent and on your patch (one
that fails only on your patch is a note): check it against the task, then repair the cause, or
leave the code as it was, and call again, with `reason` in one line if you leave it: only a reason rejects a finding, and a
call with neither gets the same finding back. `wait` means another step is running, so wait for its result, or that your
reason was a question, which rejects nothing, so ask the person first. A fresh review reads each repair, at most 3 repairs. `stop` gives the report: show it as it is, and `ending` says how the run ended: clean,
fixed, contested, open or untested. A review that
reproduces nothing is not evidence the work is right, only that this reviewer found no failure it could show, and this loop
has been measured on seven training bugs only.

## Rules that hold at every stage

1. **The producer never certifies its own output.** That holds for the agent, a model and a G6 component alike. A
   `verified` label comes only from an independent check that could have failed.
2. **The size of the blast radius sets the gate.** Reversible, local work proceeds with checks. Irreversible,
   outward or high-stakes work waits for a person.
3. **Memory is not the context window.** Keep decisions, standards and evidence in files and in G6's stores, with
   their sources. Do not rely on a growing prompt.
4. **Measure on cases the tuner never saw.** Dev cases are for diagnosis; held-out cases are for the decision. A gain
   on the cases you looked at is not a gain.
5. **When G6 has no component for a need, say so.** Do it with ordinary tools and keep the same discipline. Note the
   gap; it may be an extension worth building.
