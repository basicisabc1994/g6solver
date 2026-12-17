# Review wlearn-fu2 3 (claude/050-wire-learn-fu2, e52f58ff..01b47167)

Rerun: `python tests/_review_wlearnfu2r3/run_review.py REV [--suite=fu2r3|fu2r2|fu2r1|fu4|fu3|fu2|fu1|lane|r1|r2|r3] [--only=NAME]`. It runs from a `git archive` snapshot of REV, one process per file, with fresh homes, no host and no model.

## 1. Verdict

**Not ready: 1 must-close finding (FU2R3-1), new in 40e0644e.** There are also two limit findings (FU2R3-2 and FU2R3-3), both present at e52f58ff.

## 2. Findings

### FU2R3-1 (must-close, new in range): a post-grant edit can turn a completed submission into a refusal
- Node: `cases/test_fu2r3_grant_timing.py::test_a_post_grant_edit_that_stops_the_closing_snapshot_still_reports_the_submission`
- Failure line: `the captured patch was submitted (1 submission) under a new grant, but after a post-grant edit the reply is a refusal without the captured digest or the disclosure: "[G6_E_GIT_SUBMODULE_REFUSED] the repository holds a submodule, or a nested repository added as one (vendor)..."`
- Trigger: after the grant, the agent vendors a library as an embedded repository (`git add vendor`).
- Cause: `mission.py:463` takes a live snapshot after `api.submit_patch` (`:456`) to decide the disclosure. `repo_tests.snapshot` raises (`repo_tests.py:1062`, `_gitlinks`). The outer `_guarded` (`mission.py:209-211`) then replaces the whole reply with a refusal.
- Effect: the patch was submitted, an attempt was used and the grant was recorded. The reply says blocked-escalated with a git error. It carries no `mission`, no granted digest and no "differs from the live tree". This breaks the case (b) contract in lead note 8c709106.
- Other revisions:
  - e52f58ff passes: it refuses before submitting, and says so.
  - 0f97041d passes: there is no dialog and no grant, so the test does not apply.

### FU2R3-2 (limit): a submission the runtime refuses for size keeps its grant
- Node: `::test_a_patch_the_mission_refuses_as_too_large_leaves_no_grant`
- Setup: the real `api.submit_patch`, and `calc.py` over `runs.MAX_ARTIFACT_BYTES`.
- Failure line: `the mission refused the submission ('m'), nothing was submitted, yet the patch grant recorded just before it stays: ['5feab56afa8e']`
- Cause: the grant is recorded at `mission.py:453-455`. The runtime's size cap (`runtime.py:482-483`) and its status and awaiting checks (`:485-494`) run inside `api.submit_patch`, after it.
- Effect: the grant is bound to this mission and these bytes, which are always refused. So nothing can run that the person was not shown, but an orphan consent record stays.
- Other revisions: e52f58ff fails the same way; 0f97041d passes (no grant).

### FU2R3-3 (limit): a mission cancelled while its review ran still gets the grant
- Node: `::test_a_mission_cancelled_while_its_review_ran_records_no_grant`
- Failure line: `...refused the submission ('[G6_E_MISSION_REFUSED] mission … is cancelled, not active: nothing is waiting'), yet a patch grant was recorded after the review: ['f61deba…']`
- Cause: the awaiting check runs once, at `mission.py:395`, before the review. Nothing re-reads the mission between the review and the grant (`:453`).
- Effect: concurrent state changes (a cancel, or another submit taking the unit) happen after the grant. They leave a grant for a submission that never happened. When the unit is open again, the next submit of the same bytes asks no one (the FU2R2-3 shape).
- Other revisions: e52f58ff fails; 0f97041d passes.

## 3. Answers

**(a) Opaque collected ids.**
- Caller selections cannot reach the opaque path. Collected ids come only from the confined run's own report, nothing runs them again, and caller ids still pass `_test_id` and the grammar.
- Matching is exact string equality: no case folding, normalisation or trimming. A selection with a parameter matches only an equal id (`report_covers`).
- Residual parsing: a collected head starting with `-`, `@` or `:`, or holding a drive or `..`, is still refused. The cost is evidence ("uncertain"). Not tested.

**(b) Device stems.**
- `test_fu2r3_device_spellings.py` passes at head. Every spelling Python's `is_reserved` flags is refused lexically with G6_E_INPUT_VALIDATION: superscripts, `CONIN$`/`CONOUT$`, any case, extensions, trailing dots or spaces, directory segments. Those spellings are 4/4 failing at e52f58ff and 0f97041d.
- `com0`/`lpt0` are not devices on this Windows 11.
- The lane's door test passes.

**(c) Grant timing.**
- Freshness, review, confirmation and decline all precede the record, and `before_record` raising records nothing.
- Refusals after the grant: FU2R3-2 and FU2R3-3.
- An edit between `fresh()` and the record is benign. The grant binds the captured bytes, submit uses them, and the disclosure is computed afterwards.

**(d) Disclosure.**
- The controls pass at head:
  - The granted digest is present and the disclosure is absent when the trees match.
  - The disclosure is present after an edit.
  - The live snapshot digest never appears.
- The note appears only in `mission.captured_patch`. The warning cards, status and the certificate carry none, and none shows a live-tree digest.
- FU2R3-1 drops the disclosure entirely.

**(e) Regressions at 01b47167.**
- Lane files:
  - harness fu2_repair3: 339 passed
  - core fu2_repair3c4: 5 passed
  - core fu2_repair2: 139 passed
  - core test_consent_binding.py: 36 passed, 10 failed. The failures are improve-loop nodes failing with `G6_E_LOOP_CANNOT_OPEN`, identical at e52f58ff, so they are environmental. Its lead-note node passes.
- Earlier suites: fu2r2 (11 passed), fu2r1 (5), fu4 (4) and fu3 (9).
- Not rerun by me: fu1, fu2, r1-r3 and the older lane files. Ops report them GREEN.

Lead notes:
- The 3c4 runtime-order node is not weaker than its ruling; with `test_mcp_edit_inside_allow_execution_records_no_grant` it pins the precondition's effect.
- In `test_edit_after_grant_submits_captured_patch_with_disclosure`, `live not in text` is vacuous: it is a replay-tree digest the reply never computes. My control checks the live snapshot digest instead.

## 4. Unreproduced suspicions

- `g6_review_patch(tests=["nul::t"])` reads the tree before `_run`'s gate: snapshot, git diff and `capture_sources`, because `nul` "exists". It still ends in G6_E_INPUT_VALIDATION. This predates the range and applies to every grammar refusal at that door.

## 5. Stopped tests

- None of mine.
- Lane and earlier-suite skips are as stated: AppContainer, POSIX-only rows and WinError 1314.
