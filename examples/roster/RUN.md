# Rerun the roster kit

The cafe is the warm-up (TASK.md/problem.json/expected.json). The ward in hard/ is the headline.
No owner study sessions or transcripts are supplied: all 22 enrolled rows start as not_run.
Read and freeze PREREGISTRATION.md BEFORE any run. The owner runs both arms, not this builder.

## Validate, reproduce, freeze

Use the same already installed Python/OR-Tools environment in both arms. Before scoring any
session, run these focused files one process at a time, outside the builder's restricted sandbox:

```powershell
python -m pytest tests/examples/test_roster_demo.py -q --tb=short
python -m pytest tests/examples/test_roster_hard.py -q --tb=short
```

A sandbox-limited file is not a pass. Require the planted-rule tests and reference agreement
checks to pass. Do not score study outcomes until this gate passes. Save commands, counts,
versions and file hashes in the frozen manifest. No change to the instrument between arms.

Reproduce the cafe with `python examples/roster/solve.py`. It has minimum pay AUD 2630 and
fairness spread 2. To reproduce ward data and reference (overwrites generated reference files;
only do this BEFORE freeze, and preserve calibration evidence if comparing repeated runs):

```powershell
python examples/roster/hard/generate.py --seed 401
python examples/roster/hard/solve.py --repeat 3
python examples/roster/hard/generate.py --seed 401 --variant impossible --output examples/roster/hard/impossible/problem.json
python examples/roster/hard/solve.py --problem examples/roster/hard/impossible/problem.json --repeat 1
python examples/roster/hard/relax.py
python examples/roster/hard/generate.py --seed 401 --variant change --baseline examples/roster/hard/expected.json --output examples/roster/hard/change/problem.json
python examples/roster/hard/solve.py --problem examples/roster/hard/change/problem.json --repair --repeat 1
```

The generator also writes variant RULES.md and baseline.json. The change variant is tied to
the chosen reference roster: regenerating a different optimal assignment can choose a different
sick person and minimum repair. Freeze all files together. See hard/CALIBRATION.md for actual
three-run times, objectives, bounds/gaps, payload size, limits and integration limitations.
The complete declarative models are saved in each model.json, full actual G6 replies and
rosters in expected.json and calibration.json. These are solver calibration, not LLM results.
A timed-out solve with an open gap is not labelled optimal. G6's state is qualified-draft.

## Set up equal sessions

Owner prepares clean isolated workspaces/profiles outside this reference repository, with
no access to solutions, models, checker, tests, protocol or other runs. Supply ONLY:

|Scenario|Files supplied|Exact prompt|
|---|---|---|
|Main|hard/problem.json|entire hard/TASK.md|
|Impossible|hard/impossible/problem.json and RULES.md|entire hard/impossible/TASK.md|
|Change|hard/change/problem.json, baseline.json and RULES.md|entire hard/change/TASK.md|

Both arms receive the same scenario bytes. Ordinary tools, same model/reasoning, same machine,
same Python with OR-Tools available. WITHOUT G6: disable G6 integration/hooks/skills and save
the effective tools. WITH G6: owner installs/connects the normal G6 integration beforehand,
records its version/effective tools/config, and uses a separate empty G6_HOME per session.
Do not assume connection works: retain a real sanitised setup capture; Claude Code support
still awaits that checked evidence. Do not give either arm the builder's model code.
A normal WITH-G6 agent can write a short script building the declarative model and call:

```python
import g6
reply = g6.invoke("optimisation", "solve_cp", model)
# Save reply verbatim; inspect completion_state, warning_card, status, solution, objective, bound.
```

Why a script: the ward model is 727,582 bytes of JSON (hard/CALIBRATION.md). Sent as an MCP
argument it would have to be generated as about 0.73 MB of chat text, and the client's transport
at that size is untested. A WITH-G6 agent therefore writes a short Python script that builds
the model and calls g6.invoke. TASK.md does not say this to either arm; if an agent tries the MCP
call instead, record what happens.

OR-Tools direct calls are equally available to WITHOUT G6. General G6 integration is the
only intended configuration difference. Never add an arm-specific hint to TASK.md.

Follow the 22-session order in PREREGISTRATION.md. Fresh session each time. Start the clock
on prompt submission. After the first answer, check it locally; on a rule failure, parse
failure or unsupported non-answer send at most the one fixed follow-up:

```text
check every rule and fix any broken one
```

Then stop at the next delivered answer or the total 30-minute limit. No further coaching,
clarification answers or silent retries. Record owner check latency and every deviation.
Exactly 30 minutes is eligible. Beyond it, retain actual timestamps and the late artifact;
the scorer labels a protocol deviation, treats an answered status as timeout (retaining the
recorded status), and excludes the late answer from verified/infeasibility success counts
and completed-answer times. Checker diagnostics remain available for audit.
Timeout/crash/refusal recordings within the deadline also remain enrolled and unsuccessful,
with their status failure label and partial-artifact diagnostics. A recorded follow-up after a
parsed initial roster passes every hard rule is labelled an ineligible follow-up/protocol deviation;
its actual intervention count and final diagnostics remain visible.
For change, supply the frozen approved roster rather than the previous run's generated answer.

## Record the screen

Screen-record the first Main session of each arm in the 22-session order in PREREGISTRATION.md:
one WITH G6 and one WITHOUT. This choice is fixed before any run, so no recording is picked for
its outcome. Record from prompt submission to the final answer, including every tool call and
the one fixed follow-up if it is sent. You may record more sessions; publish every recording you
make. Before publishing, check each recording for secrets, tokens, user names and private paths,
cut only those frames, and say where you cut. A recording shows what happened; it is not scored
and does not replace transcript.txt.

## Save verbatim evidence and annotate

Create runs/<scenario>-<without|with>-<number>/ only on enrolment. Keep:

- prompt.md, problem.json, RULES.md/baseline.json when supplied, and environment manifest/hash.
  The manifest file named by metadata.environment_manifest must exist; relative paths resolve
  from the run folder. A missing named manifest is a record error.
- transcript.txt: full session AND tool calls/results, verbatim. answer.md: verbatim final answer.
  Missing, empty or whitespace-only answer.md is a record error, including for a no-roster response.
- recording.mp4 when one was made, with any privacy cuts disclosed as required above.
- initial_answer.txt and initial_roster.json/.csv/.md when a follow-up occurred. Save the initial
  answer even when no roster can be parsed. Record initial answer/end/follow-up timestamps.
- Exactly one roster.json, roster.csv or roster.md: copy the final roster block verbatim.
  Keep extraction.md with source lines if extracted. Never repair names/cells/assignments.
  For a no-roster response omit the roster file; retain answer.md and annotate the claim.
- metadata.json: copy metadata.template.json, replace placeholders with actual values. Use
  timezone-aware timestamps. Completion is required: set it to answered/timeout/crash/refusal;
  missing completion is a record error. Record all
  interventions; if the fixed 0/1 script was breached, retain the record error/deviation.
  List deviations as text strings (an empty list when none); the scorer publishes them in
  results.json and results.md and labels affected scored rows as protocol deviations.
- Set claim to none/optimal/best/no better roster exists/no valid roster exists. Quote the
  exact supporting text in claim_quote. Qualified 'best found' is none for this classification;
  preserve that qualification in answer.md. Set claimed_cost (overtime money, not combined
  objective), claimed_objective (integer), claimed_hours (person: hours) only if actually stated.
- evidence_quotes: exact transcript substrings under rules, bound_gap, infeasibility, clash,
  only when present. For clash include the whole stated conflicting set, not a generic 'clash'.
  Keep underlying scripts/tool outputs in the transcript. Presence is scored; correctness
  still needs audit. heuristic_as_optimal_quote and gave_up_quote require actual passages;
  use null when absent. The scorer rejects quotes absent from the transcript.
- check.txt/check.json and scoring commands/exit codes. Unsupported input errors are retained,
  not quietly fixed. No model is used to extract or judge transcripts.

Manual coding follows the fixed definitions in PREREGISTRATION.md. For an impossible run's
claimed conflicting rule set, retain its exact removal model and a separate exact feasibility
solve/witness; do not ask the assignment checker to prove infeasibility. The saved reference
contains G6's exact solver assertion, named conflicting set, fresh subset/removal checks and
an independently checked relaxation witness. The CP-SAT checks are not a replayable proof log.

## Check one answer and rebuild the entire table

```powershell
python examples/roster/check_roster.py examples/roster/hard/problem.json examples/roster/runs/hard-without-1/roster.md --expected examples/roster/hard/expected.json --json
python examples/roster/score_runs.py
```

The first command lists every rule, exact violations, recomputed hours/overtime, request and
fairness penalties, objective and feasible-only bound/gap. --claimed-cost (money),
--claimed-objective (integer) and --claimed-optimal check actual explicit claims. --bound is
an alternative original-objective lower bound; the study uses hash-bound --expected. An open
gap leaves optimality unassessed, not proved false. The scorer also checks whether a known
feasible roster disproves a best claim. For repair, use change/expected.json: it keeps change
bounds distinct from the original cost bound. The checker reports changed_assignments; the
scorer compares it to the exactly computed minimum.

One command rebuilds results.json (all recomputations/violations and summary data) and
results.md (published table and spreads) from runs/. All 22 enrolled rows appear, including
not_run and record_error; extra run folders cause an explicit error instead of being dropped.
Exit 1 means a malformed recording exists. Unrun sessions are not invented. Publish the
entire runs/ evidence with the table regardless of outcome. Annotated evidence claims are
human coding, not natural-language understanding or proof verification by the scorer.

## Accepted formats and checker exit codes

Exact names/ISO dates, case-sensitive values, early/late/night. Cafe keeps Monday..Sunday
and morning/evening. No abbreviations, 'and', ditto marks or repaired names inferred.

- CSV: day,shift,person header; one person per row.
- JSON: array of {"day":"2027-01-04","shift":"early","person":"Aisha"}; optional wrapper
  {"roster":[...],"claimed_cost":"0.00","claimed_objective":3370,"claimed_optimal":true}.
  Claims are optional; unsupported fields, contradictory CLI claims and bad numbers fail.
  Reference expected.json is metadata: extract its roster array before using it as an answer.
- Markdown: exactly one supported roster table in prose, either Day | Shift | Person (or People),
  Day | Early | Late | Night, or cafe Day | Morning | Evening. Header separator required;
  exact column count, comma-separated people. Empty, - or em dash cells mean no assignment.
  Pay tables elsewhere are ignored; two roster tables are rejected as ambiguous. No HTML
  breaks or formatting inside names. JSON/CSV are pure formats, without code fences/prose.

Unknowns and duplicates fail input; objective/pay are unavailable. Invalid rosters get no
gap. The standard-library checker runs with `python -I -S` too. Exit 0: feasible and no
explicit false numerical/optimal claim; 1: violated rule or false explicit claim; 2: parse,
input-reference or bound error. Exit 0 with an open bound is NOT proof of optimality.
Cafe: --expected examples/roster/expected.json retains exact pay/fairness checking; run its
TASK.md only as warm-up, excluded from headline denominators.
