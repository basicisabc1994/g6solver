# Review 2 of claude/050-w2b-p2-fu4, range bb5ae45e..3717fa0f (base c7e497ec)

## 1. Verdict

No must-close. Review 1's F1 and F2 are closed at every entry point I tested. Two limits remain. Each has a failing test, and neither is a must-close under the rulings as written.

Rerun: `python tests/_review_w2bp2fu4r2/run_review.py --rev REV tests/_review_w2bp2fu4r2/test_review.py -q --tb=line`. The default plugin is review 1's `tests._review_w2bp2fu4r1.review_fixtures`.
- At 3717fa0f: 5 failed, 147 passed, 3 skipped. The 5 failures are the two limits.
- At c7e497ec: 34 failed, 118 passed, 3 skipped.
- The 3 skips are shapes that the record refuses to store (NaN, inf, 2**64).

## 2. Findings

### L1 (limit, pre-existing): a committed meter row missing `runs`, `seconds`, `max_requests` or `max_runs` still reads as effective
- Node: `test_b_limit_other_required_meter_fields_missing_is_not_effective[runs|seconds|max_requests|max_runs]`.
- Result: fails at 3717fa0f and also at c7e497ec. The `[meter_id]` case passes on both.
- Cause: session_frame.py:420-422 checks presence only for `requests` and `max_seconds`. The typed loop below it checks the other fields only `if field in event.data`. The schema (typed_schema.py:80) marks all six as required.
- Why it is a limit: the rulings (fu4 review 1 F2, N51 (B), N53, N54) name only `requests` and `max_seconds`. The N54 doc text says "only" those fields make the record unreadable. No released writer produces this shape (see (c)).
- Effect: self_view reads only the ceilings. A row missing `max_*` is effective but is classed neither fast nor slow. A row missing `runs` or `seconds` with fast ceilings shows as fast.
- FOR LEAD: decide whether the list of required fields is exhaustive. Extending the check to every required field would be a one-line change.

### L2 (limit, new in repair 2): `copy.copy(Review)` now raises TypeError
- Node: `test_a_limit_shallow_copy_of_a_review_still_works`.
- At 3717fa0f: `TypeError: Review.__new__() missing 1 required positional argument: 'boundary'` (copyreg calls `cls.__new__(cls)`).
- At c7e497ec: passes.
- No src caller copies or pickles a Review (grep). Pickle already failed at base because of the `threading.Lock`. The failure is a crash, not a bypass.

## 3. Answers

(a) F1 is closed at both doors (python and mcp):
- review 1's n1 nodes pass;
- two earlier unlinked own decisions no longer void a third review;
- a second own decision appended after the `__new__` baseline is still in-window and fails closed (slow, no link).

Every route that skips the baseline fails closed: slow, `not_recorded`, no `review_invoked`. These routes are:
- a subclass whose `__new__` skips `Review.__new__`;
- `object.__new__` followed by `__init__`;
- an explicit `_opened=None`.

The plain direct Review on the same path opens fast (the control). Re-entering `__init__` uses the stale baseline and never reclaims the first decision. Copy is L2; pickle failed before. Frame.open_review is the only src constructor, and it passes `_opened`.

(b) F2 is closed for the ruled shapes. 39 malformed shapes all return `((), UNREADABLE)` and none crashes:
- missing fields; a non-bool `complete` (None, 0, 1, 1.0, str, list, dict, missing);
- bool-as-int; negative values; NaN, ±inf and -0.0; values over MAX_U and MAX_N;
- str, None, list or dict values; a list or dict `meter_id`.

Extra or nested keys do not rescue a bad row. A well-formed row with `complete=False`, an int `seconds`, a float ceiling or extra keys stays effective, both in a synthetic record and on disk. The other required fields are L1.

(c) No upgrade regression. The released 0.4.0 writer (b4e363eb), run in a subprocess, wrote slow and fast review snapshots with `complete` False and True. At HEAD, both slow rows read as effective with status None.
- In 0.4.0, budget_snapshot is written only by `SharedBudget.snapshot` (through `append_typed`, which runs `schema.validate` before `_append`) and by the session-scope storage anchor (all fields).
- `accepts()` is unchanged from 0.4.0 to HEAD.
- Every shape that HEAD reads as unreadable is rejected by 0.4.0's `validate` (39/39).

(d) The LN is honest. The `__init__` AST digest is 7d8d1fb6... at c7e497ec and f93d485a... at 9c9c7429, at 3717fa0f and in the loaded module. The LN changes no assertion count in either file. The only removed lines are 2 digest constants and 1 fixture line, and review 1's folder is unchanged since bb5ae45e. `__new__` holds no inventory marker, so it needs no pin.

(e) The doc matches the code: the baseline is taken before initialization, `complete=False` counts, and missing `requests`/`max_seconds` or a non-bool `complete` makes the record unreadable. Nit: "Only ..." does not mention a list `meter_id` (unreadable) or the fields in L1.

(f) Prior suites at 3717fa0f vs c7e497ec: 0 head-only. Fixed: review 1's 5 nodes and fu3r3's digest node. fu1/fu2 were rerun with Python312 (pytest_timeout) and match. rv_r1 `test_disk_record_can_bind_in_this_sandbox` fails at both revisions (FileExistsError).

## 4. Unreproduced suspicions (not counted)
- Two concurrent reviews in one invocation, the first still unlinked when the second's `__new__` runs. The second now treats the first's decision as past work, so both could open fast. The reader's `original_modes` check should void a mismatched link, but I did not test this.
- The direct path now reads the run chain twice per construction (`__new__` and `__init__`).
