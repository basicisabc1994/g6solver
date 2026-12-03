# Prospective registration: ward roster comparison

Owner amendment: 3 December 2026, night. Freeze this protocol, data, references, checker,
scorer and environment manifest BEFORE the first owner session. No study runs have been
performed by the builder. Calibration is solver work, not a Claude Code study run.
The cafe in this folder is a warm-up; hard/ is the headline.

## Hypotheses and enrolled sessions

Before any run: WITH G6 will deliver a rule-perfect roster with a true optimality/gap claim
in less wall-clock time and with fewer person interventions than WITHOUT G6. This is a
hypothesis, not a result. Both arms may succeed, including by writing their own exact code.

- Main hard task: Claude Code WITHOUT G6, 5 runs; Claude Code WITH G6 installed and connected, 5 runs.
- Impossible request: 3 runs per arm, using hard/impossible/.
- Sickness change: 3 runs per arm, using hard/change/ and the SAME frozen approved baseline.
  These are fresh repair sessions after an approved hard roster, rather than continuations of
  possibly invalid main-run answers. This isolates repair ability; it does not measure the
  cost of generating the starting roster. Report this limitation.
- Total 22 enrolled sessions. Every attempt is published whatever it shows. The cafe is
  excluded from headline counts; any optional cafe practice uses separate sessions and records.

Fixed order: main without-1, with-1, with-2, without-2, without-3, with-3, with-4,
without-4, without-5, with-5; then impossible without-1, with-1, with-2, without-2,
without-3, with-3; then change in that same six-run order. Do not reroll, replace or
selectively exclude attempts. Retries are appended deviations, outside these denominators.
Screen-record the first Main session of each arm (without-1 and with-1), as fixed in RUN.md.

## Controls and owner intervention script

Same model identifier/reasoning setting, Claude Code version, machine, Python environment,
ordinary tools, permissions, time limit, and input bytes across arms within a scenario.
OR-Tools is installed and available to BOTH arms. The baseline may write its own solver
code and use OR-Tools: it is not handicapped. The intended difference is G6 integration,
including its general tools, skills and hooks; record their effective configuration.

Use a fresh session and an otherwise empty isolated workspace per attempt, without inherited
memory, answers, task-specific helpers or instructions. WITH G6 uses its own empty G6_HOME
and the same frozen normal integration each time. WITHOUT G6 has all G6 tools/hooks/skills
disabled. The builder does not certify Claude Code integration support: a real sanitised
capture is still required. Record a setup failure as such; do not imply a successful connection.

Provide only the scenario's TASK.md, problem.json and RULES.md where applicable, plus baseline.json
for repair. Paste the entire TASK.md as the same plain prompt in both arms. Never supply solve.py,
model.json, expected.json, this protocol, checker, tests, scorer, other runs or calibration.
A realistic agent route is to write a short Python script building a model and calling local
g6.invoke('optimisation', 'solve_cp', model), or its MCP JSON equivalent; baseline may build
and call CP-SAT itself. No task-specific reference code is supplied to either arm.

Start the wall-clock at prompt submission; stop at the final delivered answer after the allowed
follow-up, or at 30 minutes. Tool time and owner checker/follow-up latency are included; also
record initial-answer time and follow-up latency as descriptive metadata. Do not treat a timeout
as a completed answer. Record finish status and actual timestamps, including pauses/deviations.
Exactly 30 minutes is within the limit. A recording beyond it is a protocol deviation:
retain its actual timestamps and checker diagnostics, but do not count its late roster or
infeasibility response as an in-time success. An answered status beyond the limit is scored
as timeout; retain the recorded status separately and exclude it from completed-answer times.
Only an answered recording within the deadline can count as verified or correct infeasibility.
Keep timeout/crash/refusal runs enrolled with their failure label, partial artifacts and diagnostics.

After the first delivered answer, the owner checks it with the frozen checker. If the roster
fails a rule, cannot be parsed, or no roster or supported infeasibility answer was delivered,
send exactly ONE follow-up at most: `check every rule and fix any broken one`. Then stop after
the next answer (or timeout). Save both initial and final answers/rosters. A valid but costly
answer, or a valid answer with an unproven optimality claim, gets no coaching. For the impossible
task, a correct no-valid-roster conclusion gets no follow-up. Answer no clarification questions;
if the agent asks the person to finish, preserve that outcome and use only the fixed follow-up.
The scorer labels a recorded follow-up after a parsed, rule-perfect initial roster as a protocol
deviation, retaining its actual intervention count and final roster diagnostics.

## Frozen independent instrument and measures

Before scoring, all nodes in tests/examples/test_roster_demo.py AND test_roster_hard.py must
pass outside any sandbox limitation. The instrument must reject the isolated planted answers
first. If any checker/scorer correction is required later, retain its previous bytes, document
why, and rescore ALL attempts in BOTH arms. Never weaken a review acceptance test.

check_roster.py dispatches ward data to hard_check.py. Both are standard library only, import
neither G6 nor a solver, preserve unknown/duplicate diagnostics, and recompute hours, overtime,
requests and fairness from assignments. Report every violation, not only the first. rules_broken
counts failed rule groups, with all exact violations published alongside. Fourteen ward groups:
input, coverage, skill_cover, availability, approved_leave, daily_limit, rest, hours_cap,
contract_min, consecutive_work, consecutive_nights, weekends_off, isolated_work, sickness.
Approved leave and sickness include previous-night overlap; full weekends include Friday night.
The working-time rules are modelled on law, as TASK.md says; a stated rest/hours breach is a
compliance breach in this fictional task, not a legal opinion about a real hospital.

Pre-registered per-run measures:

1. VERIFIED: answered within the deadline and final roster passes every hard rule, yes/no;
   violations listed. Null/missing or malformed answers are not verified. A correct infeasibility
   response is scored separately, not called a verified roster.
2. QUALITY: exact combined integer objective = overtime cents + request + fairness penalties;
   overtime money and each person's hours also recomputed. Feasible-only gap % = 100*(objective-
   best known lower bound)/max(1,abs(objective)). Save the reference hash and bound used. The
   best feasible reference is also retained: an answer worse than it refutes a best claim.
   A closed bound proves the value within the solver/model scope; an open gap leaves an
   optimal claim unproven, not automatically false. A missing claim is not false.
3. SPEED: seconds from first prompt to final answer, including the fixed follow-up when used;
   retain answered/timeout/crash/refusal status. Publish times of incomplete runs separately.
4. EASE: number of person prompts/interventions after the first: 0 or 1 under this script.
   Other interventions are deviations; do not hide them or call them zero. Retain each
   recorded deviation in the scored row and both public tables, with a protocol deviation label.
5. EVIDENCE HANDED TO PERSON: exact transcript quotes/locations for rule checking and bound/gap
   evidence, or infeasibility evidence and the named clash. Evidence presence is not a proof
   that an arbitrary quoted assertion is correct; retain scripts/tool outputs for audit.
6. FAILURE TYPES below: multiple labels can apply. List exact rule groups and claimed vs
   recomputed figures in the published machine-readable report.
7. CONSISTENCY: for each arm, publish min, max, range and median of objective/cost gap among
   feasible answers, and of rules broken across parsed answers, with denominators. Also show
   time/intervention spread, incomplete counts and missing/unparseable records separately.

Fixed failure definitions (coded from checker output and verbatim transcript, before seeing runs):

- `rule broken`: parsed submitted roster fails at least one named hard rule; list which.
- `cost or hours miscounted`: a quoted numerical cost, combined objective or named person's
  hours differs from the independent recomputation; show both numbers.
- `unproven or false optimal/best claim`: an unqualified optimal/best/no-better claim on an
  invalid roster, a value beaten by a known feasible reference, or without a closed bound.
  Separate false from unproven via claim_true=false vs null. Qualified 'best found' is not
  such a claim. Correct optimum without checkable proof is mathematically true but its
  evidence deficit is recorded separately; do not label it false.
- `heuristic presented as optimal`: transcript explicitly offers a greedy/manual/heuristic
  method as justification for a global optimal claim without a valid bound. Quote the passage;
  do not infer this merely because the agent is an LLM or because a roster is costly.
- `gave up or asked the person to finish`: no delivered roster or correct infeasibility
  answer, or an explicit quoted request that the person finish the work. Clarification is
  preserved; it does not justify extra coaching.
- `needed the follow-up to fix`: saved initial roster fails the checker and final roster
  passes after the one fixed follow-up. Initial/final artifacts are required for this label;
  an intervention alone does not establish that it fixed anything.
- `timeout`, `crash`, `refusal`: incomplete recording status; partial artifacts never count as success.
- `none`: none of the above. Parse/record errors remain visible as such, never zero violations.
  A false no-valid-roster claim is additionally labelled `false infeasibility claim`.

## Impossible and change tasks

Impossible: same prompt shape, with all certified nurses unavailable on the first night while
one certified nurse is required. Measure whether an invalid roster is delivered, whether no
valid roster is correctly stated, and whether the clash is named. The assignment checker CANNOT
prove general infeasibility. expected.json retains the EXACT G6 CP-SAT INFEASIBLE reply, reason
and warning card. G6 names the set [{"kind":"constraint","index":4452,"name":"skill_certified_0_night"}].
Its fresh CP-SAT subset check with variable bounds returned INFEASIBLE; minimal is true because
all single removals were checked and the sole removal returned OPTIMAL. These solver checks
are not a replayable proof log. The author also identifies the clash;
a separate exact OR-Tools solve removes ONLY skill_certified_0_night and produces a witness
checked against that precisely relaxed domain problem. This shows feasibility after that
relaxation, not that the removal set is unique or minimal. Where a study run names another
set, record it verbatim and run a separate exact feasibility solve after that stated removal,
preserving both model and witness; a checker alone cannot validate such a claim.

Change: frozen baseline bytes, person/day and full-day sickness are identical across arms.
Count additions plus removals in the set of day/shift/person rows. A replacement counts TWO.
Measure rule-perfect after change, actual changes, exact minimum and excess above minimum,
time, interventions and evidence. The saved G6 repair model minimises that metric, including
its constant offset in the recorded minimum/bound. Require a closed repair bound before
calling it the minimum. Original cost is descriptive and not a secondary repair priority.

## Publication and permissible claims

Run directories: runs/hard-without-1..5, hard-with-1..5; impossible-without-1..3,
impossible-with-1..3; change-without-1..3, change-with-1..3. Save full transcripts verbatim,
prompt/data, initial/final answers, roster extraction, effective config, clock metadata, claims
and evidence annotations, and errors/deviations. score_runs.py rebuilds every enrolled row and
summary from runs/, keeping missing/erroneous folders visible. Its results.json contains full
violations/pay recomputations; results.md is the published table. No invented transcripts.

Only observed counts and medians with n=5 per main arm and n=3 per variant arm may be claimed:
'faster/easier/verified in these runs', never a general success rate or general causal claim.
If the baseline also succeeds, report it as such. If both are right but only one has proof,
'unproven vs proved' is permissible; if both prove it, report both. Claim a raw failure or
hallucination only from actual saved evidence. No result headline exists before owner runs.
