# Frozen ward calibration, seed 401

These are local solver calibrations, not Claude Code sessions or evidence of an arm advantage.
Generate with generate.py --seed 401, then solve.py --repeat 3. OR-Tools 9.15.6755,
Python 3.12.11, Windows; exact interpreter/platform strings are in expected.json.
No model/provider request is involved. CP-SAT's default search worker policy is retained by
G6; it exposes no worker/seed setting here. Repeated answers and runtimes can vary. The shared
machine had other processes; these times do not establish an isolated performance benchmark.

26 staff (16 seniors, 9 certified), 28 days, 84 shifts, minimum 336 assignments. Skill sets
overlap. Every person has a contract, minimum hours, availability, approved leave, and eight
soft requests. Weekends/rest/leave use actual hour intervals, including Friday night overlap.
The saved best roster has 337 assignments because coverage is a minimum, not exact.

|Repeat|G6 end-to-end seconds|G6 solver-stage elapsed seconds|Status|Objective|Lower bound|Gap %|
|---|---:|---:|---|---:|---:|---:|
|1|61.077746|60.825857|FEASIBLE|3550|3410|3.943662|
|2|60.339709|60.315429|FEASIBLE|3540|3410|3.672316|
|3|60.387272|60.357865|FEASIBLE|3540|3440|2.824859|

Every call set time_limit=60, G6's MAX_TIME_LIMIT_S. Model construction, extraction and G6's
checks make measured elapsed time slightly greater than the CP-SAT search limit. No artificial
sleep/delay or repeated solve inside a timed calibration was used. Calibration follows the
brief's open-gap alternative: all three gaps are below 4%, reported explicitly. Optimality
was NOT proved within the search limit. This threshold is a calibration description, not a
guarantee on other machines or future repeats. Seed 401 was retained; no competing seed was
selected after study outcomes (there are no study outcomes).

Best known original-objective bound across these solves: 3440. Best feasible objective: 3540;
0 overtime cents, 2740 request penalties, 800 fairness penalties (6 maximum nights, 2 maximum
weekends touched). Gap uses (objective-bound)/max(1,abs(objective)). All three rosters passed
the separate domain checker during generation. A standalone `python -I -S check_roster.py`
also passed the saved incumbent: fourteen rule groups, objective 3540, gap 2.824859%.
This does not replace the planted-answer pytest gate, which is sandbox-limited for the builder.

Full actual G6 replies, warning cards, model checks and rosters are in calibration.json and
expected.json; the exact model is model.json. State is qualified-draft, never 'verified' by
G6. Bounds and infeasibility rest on CP-SAT's assertion about the supplied model. The checker
tests domain feasibility/objective; it neither proves a lower bound nor general infeasibility.

Earlier exploratory solves used leave on shift-start dates. That was strengthened to full
calendar leave before the final three solves; those earlier results do not bind this task.
Their raw records are retained in calibration-history.json, labelled superseded, including a
44-second optimum that is NOT an optimum claim about the final instance. No data or current
bound was taken from those superseded runs.

## Size and realistic agent route

- 2524 variables, 4850 constraints, 36786 nonzero coefficients.
- G6 solve limits: 5000 variables, 5000 constraints, 100000 nonzeros (programmes.py).
- STRUCTURAL_LIMIT = 100000 items per relevant list/mapping (schema.py); name lengths fit
  the 200-character limit. Finite integer coefficients/bounds, time_limit=60.
- Compact model JSON: **727582 UTF-8 bytes** (before file newline translation). Plain problem
  data are much smaller; the agent reads those and writes the loops to build the model.
- G6's g6_invoke MCP endpoint accepts params_json as a string, decodes this JSON shape, then
  applies the same typed model/solving limits. There is no configured byte/character cap in
  that endpoint's decoder. At this size G6's MCP input/schema can carry it; the calling client's
  tool/context/transport limits are not established by this local calibration. No real Claude
  Code MCP capture was made. Prefer a short agent-written Python script calling
  g6.invoke('optimisation', 'solve_cp', model) so 0.73 MB need not be generated as chat text.
  The equivalent MCP call is g6_invoke(component='optimisation', op='solve_cp',
  params_json=json.dumps(model)); do not confuse this with having tested that client transport.

The reference builder is withheld from both study arms. The baseline can write equivalent
OR-Tools code in the same environment; G6 is not granted exclusive access to exact solving.

## Impossible and sickness references

Impossible: first night requires a certified nurse, while all nine certified nurses are
unavailable. On this rc, G6 returned blocked-escalated, code G6_E_OPTIM_INFEASIBLE, status INFEASIBLE,
and named [{"kind":"constraint","index":4452,"name":"skill_certified_0_night"}]. expected.json
retains the entire reply verbatim. G6's fresh CP-SAT check of that subset with variable bounds
returned INFEASIBLE; minimal is true: all single removals were checked, and the sole removal
returned OPTIMAL. These are solver checks, not a replayable proof log or an independent
derivation of CP-SAT's proof. The author also identifies the clash. A separate
exact OR-Tools solve removes ONLY skill_certified_0_night and returns OPTIMAL. Its runtime is
recorded in expected.json, and its witness passes every remaining domain rule. This is a feasibility
witness after the stated relaxation, not an independent proof of the original infeasibility.

Change: Chloe is off sick on 2027-01-18. Starting roster has 337 rows. CP-SAT returned OPTIMAL
in 0.974631 seconds end to end. Repair linear objective and bound are both -334; adding the
constant 337 gives **3 changes**, the exact minimum. The revised roster independently passes
all rules. Its original objective is 11620, descriptive only: repair minimises changes, with
no secondary original-cost objective. Reference files retain the original lower bound and
repair bound separately, so a negative offset objective is never mistaken for a cost bound.
