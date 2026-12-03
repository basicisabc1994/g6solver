# Formats and reproduction details

Follow [README.md](README.md) for installation and the runnable walkthrough.
Run commands from the repository root. The checkers use only Python's standard
library, including under `python -I -S`; the solve scripts need G6's `optim` extra.

## Accepted answer formats

Use exact names and dates, with case-sensitive values: Monday through Sunday and
morning/evening for the café; ISO dates and early/late/night for the ward. Each row
assigns one person. No abbreviations or inferred repairs are accepted.

`check_roster.py --answer answer.md` reads exactly one fenced block labelled json
or csv: either a JSON array of objects with exactly `day`, `shift`, `person` keys,
or CSV with header `day,shift,person`. Put explanations and totals outside it.

A fence label is its first word, in any case. Every line opening a fence labelled
json or csv starts a roster block, wherever it appears; nesting inside another
block is not interpreted. Exactly one such block must exist and be closed by a
matching fence. A malformed block fails; two or more are ambiguous even if
identical. Other labels are not read. The block's lines lose the opening fence's
indentation, up to three spaces. With no fences at all, the whole answer may be a
bare JSON roster array or bare CSV roster. Markdown tables are not read by `--answer`.

The positional roster-file mode additionally accepts a JSON object containing
`roster` and optional `claimed_cost`, `claimed_objective`, `claimed_optimal`
fields, or one supported Markdown roster table. Extra reference metadata in an
`expected.json` is not roster input: use the generated `roster.json` instead.
Multiple Markdown roster tables or separate ISO-date roster rows outside the
table are rejected. Unknown assignments and duplicates fail input and make pay
and objective unavailable. An invalid roster gets no bound gap.

## Claims and exit codes

`--expected` checks that reference metadata belongs to the exact problem bytes.
For the café it supplies pay and fairness references; for the ward it supplies an
objective lower bound and a known feasible incumbent. For repair it keeps the
minimum change count separate from the original objective's bound.

`--claimed-cost` checks money, `--claimed-objective` checks the ward's integer
objective, and `--claimed-optimal` checks an explicit claim against the available
reference. `--bound` is an alternative original-objective lower bound; it cannot
be combined with `--expected`. An open bound leaves optimality unassessed unless
a known better roster disproves the claim. The checker recomputes feasibility
and objective; it cannot establish a lower bound or general infeasibility.

- Exit 0: all rules pass and no explicit numerical or optimality claim is false.
- Exit 1: a rule fails or an explicit claim is false. This includes the `input`
  rule: an unknown person, day or shift, or a duplicate row.
- Exit 2: the roster or answer cannot be read or parsed, no single roster block is
  returned, a claim argument is invalid, or the reference or bound is unusable.

Exit 0 with an open bound does not prove optimality. The ward repair's
`changed_assignments` counts each removed and each added day/shift/person row;
replacing one person with another counts as two changes.

## Regenerate the instances

These optional commands write fresh data under `.build/roster-generated`, leaving
the stored examples intact. Seed 401 reproduces the stored problem. The sickness
instance must use the same baseline as its reference; a different feasible ward
roster can require a different repair.

```bash
python examples/roster/hard/generate.py --seed 401 --output .build/roster-generated/ward/problem.json
python examples/roster/hard/generate.py --seed 401 --variant impossible --output .build/roster-generated/impossible/problem.json
python examples/roster/hard/generate.py --seed 401 --variant change --baseline examples/roster/hard/expected.json --output .build/roster-generated/change/problem.json
```

To repeat the ward calibration, pass `--repeat 3` to `hard/solve.py` with a fresh
`--output` directory. Without `--output`, solve scripts regenerate files beside
their problem. [CALIBRATION.md](hard/CALIBRATION.md) describes the stored replies,
models, bounds, model limits and timings.
