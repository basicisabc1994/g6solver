## Deliver a coding task with G6

For a Python task, work in this order (each step in full: `lifecycle.md`).

1. **Intent.** Write the goals as numbered `requirements`, `{"id": "R1", "text": ..., "checks": [...]}`, each check a
   pytest node id.
2. **Risks.** Map each of this project's risks to a check: a repository test, a new acceptance test, or a template in
   `template_instances`: `example.v1`, `relation.v1`, `access_rule.v1`, `differential.v1`, `forbidden_dependency.v1`
   or `state_invariant.v1` (bindings and one valid instance each: `templates.md`).
3. **Hidden constraints.** One question per task by default, kept across calls. Where the task may not decide a
   behaviour, call `g6_confirm_behaviour` with the concrete scenario and its competing outcomes. The person answers
   in the client's own dialog and may allow one more question; their own setting can raise the default or set it to
   none. Only the person answers: no argument answers and you never answer for them. Never assume an answer: an
   unanswered question stays open in the report.
4. **Acceptance first, then test first.** Acceptance tests of what the person's users must be able to do, through
   the real interface; then unit tests, then code.
5. **Review.** Call `g6_review_patch` with the folder, the task and the requirements, then poll `metaharness_job`.
   Add optional inputs (`intent`, `template_instances`, `proposed_checks`) only in the shapes the tool's description
   gives; a refused call names the field to fix. If host permission `patch_review.review` is missing, tell the person
   and stop; never change permissions yourself. Show the reply's `assessment["report"]` verbatim.
   With `search` absent, an available model configured for G6 proposes checks, templates first. `G6_DISABLE_LLM`
   disables this default. Explicit `search` needs `search: {"propose": true}` to propose; `{"propose": false}` opts out.
   What it proposes runs as your proposed checks do, never passes a requirement, and gives at most insufficient evidence.
6. **Repair.** Fix what G6 reproduced, add each reproduction as a stated check, and review again. Stop after 3
   rounds, when a round changes nothing, or when the report says only the person can decide.
   Where it is unclear whether the patch or the old test is wrong, call `g6_select` with phase diagnose and the
   review reply as last_outcome: fill its proposed check from the task, with competing explanations predicting
   different results, then read which explanation the result is consistent with before repairing.
   When a G6 reply carries repair, follow its step; if by is person, tell the person and stop.
7. **Honesty.** Never call a patch `verified`, and never merge for the person. The result rests on your own tests:
   do not rewrite them to change it. The report's not-established list is the to-do list.

Loop: in Claude Code with G6's plugin, its Stop hook runs the review-until-clean loop when you finish; elsewhere,
call `g6_review_until_clean` (`lifecycle.md`).
At done, the Stop review attempts an allowed investigator before the critic, which starts from its reproduction;
G6 binds readings to its own base/patch run receipts and reports what was not reached.
For both families it uses the critic's guarded tool-less caller under the same repository review grant: Codex
investigates a Claude Code author's patch, and Claude investigates a Codex author's patch. It sees only G6's packed
instruction, issue, diff, change map, grep context, earlier round results and refusals. It cannot browse the repository.
G6 validates the JSON reply, writes new test files and runs only admitted probes inside its boundary.
The hook runs scouts only when the person names the calling client's provider in their key file:
`G6_LLM_PROVIDER=claude_code` for Claude Code or `G6_LLM_PROVIDER=codex` for Codex; own-provider scouts ask no dialog.
Its default critic runs after one client dialog per repository through `g6_cloud_grant`, even with scouts off, with the
`review:<repository hash>` source named by the prompt hint. The question lists the provider, purpose (G6's reviews
of this repository's changes), repository files, each task's text including future tasks, and G6-built model inputs.
Only the person answers; the existing consent store remembers that repository/purpose grant. Later reviews ask
nothing; another repository asks once. A no withdraws every earlier grant for that provider and the report explains
how to turn independent review back on. Unknown or unrelated unshared carried sources still refuse the send.
The report names missing consent and anything not checked. A reproduced defect returns to the agent, up to the
repair limit: a scout or reviewer case failing at parent and patch, a failed stated or confirmed check, or an
existing tier-2 test passing at base and failing on the patch. Notes, questions, proposed checks without authority,
and not-established requirements never block. The person can set `G6_LOOP_BLOCK=off` in the key file to stop blocking;
the report says it is off. `G6_LLM_PROVIDER=none` and `G6_DISABLE_LLM` still disable model calls.

`g6_premortem` keeps its intent contract for that repository and the exact task text. The Stop review reads it as
unconfirmed proposals for checks and questions: no item passes, fails or blocks a requirement by itself. Only the
person's `g6_confirm_behaviour` answer or a mission's confirmed standard gives an expectation authority.

The Stop review reuses at most five receipt-backed earlier reproductions before new proposed checks. They are
labelled retained, decide no requirement and never adopt a strategy. G6 records only its own runner's outcomes.
The first stored result discloses this local retention; `G6_LEARNING=off` where G6 runs turns recording and reuse off.
Learning is held when installation protection cannot allow it, including linked and hard-linked installs: install copies.
An ordinary `g6_review_patch` over MCP does not automatically load premortems or opt into this retention.
Use `g6_learning_history(repo, action="list")` for the local store path, counts and current learning hold, without
check source or a dialog. `action="forget"` asks the person in the client's dialog, then erases that repository's
history only if it has not changed. Decline, cancel or unavailable dialog erases nothing; execution receipts remain.

Model-free repository-literal probes are on by default, within their existing 60-second/20% cap and 150-second
minimum time left. `G6_W1_MODEL_FREE_PROBES=off`, `G6_W1_REVIEW=off` or disabled templates holds them. Their readings
remain for the person; MCP carries their count without creating a session report folder. Bound reviews record exact
source-quote checks and open the session review frame: absent cell inputs explicitly record slow mode. The shared
budget records readings; stages do not draw on it yet. No calibration configuration is invented.
Every assessment carries advisory `assessment.completion.follow_up` calls, also in the compact MCP reply's next_actions output;
the report names at most three cheapest calls. Their needs are requirements to meet, never permission or a changed outcome.

With the workflow record on, prompts and blocking Stops also carry G6's fixed summary of this session's record,
at most 600 characters, with a delivery event in that record. It calls no model and reads no artifacts.
`G6_HINTS=off` in the person's key file suppresses the prompt summary too; `G6_WORKFLOW_RECORD=off` suppresses both.

Given no `requirements` and no `intent`, a review reads candidate behaviours from the task, the repository's
tests and, where consent allows, a model; it runs their checks as proposals only and shows them in the report's
standard. None passes or states a requirement; an explicit empty list of requirements keeps the empty standard.
