# Review wlearn-fu3 1 (claude/050-wire-learn-fu3, c45e4f3b..cd2fb1bb)

Rerun: `python tests/_review_wlearnfu3r1/run_review.py REV [--suite=fu3r1|repair|fu2r3|...|lane|r1|r2|r3] [--only=NAME]` (a `git archive` snapshot of REV, one process per file, fresh homes, no host or model).

## 1. Verdict

**Not ready: 1 must-close finding (FU3R1-1).** There are also two limit findings: FU3R1-2 (new at head) and FU3R1-3 (also at base).

## 2. Findings

### FU3R1-1 (must-close): a captured file that cannot be read after the grant is reported as "differs"
- Nodes (`cases/test_fu3r1_unreadable_live_tree.py`):
  - `::test_a_captured_file_denied_read_access_after_the_grant_is_not_reported_as_differing`: a real deny ACE on the fixture's own `calc.py`, removed at teardown. The test asserts the bytes are unchanged.
  - `::test_a_captured_file_the_closing_read_cannot_open_is_not_reported_as_differing`: `open` raises PermissionError.
- Failure line: `after the grant the captured file could not be read, which establishes no difference, yet the reply says: 'Results describe the granted captured patch. The captured patch differs from the live tree.'`
- Cause: `repo_tests.snapshot` does not raise for a file it cannot open. `_digest` returns `"unreadable"` (`repo_tests.py:2877-2878`, kept at `:2918`). `mission.py:472` treats any digest inequality as a difference, so the `except` at `:473-474` never runs.
- c45e4f3b fails the same way.
- Must-close: it breaks the 12-11 ruling ("UNREADABLE is never differs"), and focus (c) names the permission error.

### FU3R1-2 (limit, new at head): a refusal after the review drops the review reply and `mission`
- Nodes: `cases/test_fu3r1_admission_replies.py::test_a_refusal_after_the_review_keeps_the_review_and_mission_reply[too-large]` and `[cancelled-during-review]`
- Failure line: `the review ran and the mission refused the submission, but the reply carries neither the review's assessment nor mission (c45e4f3b keeps both): {'ok': False, 'completion_state': 'blocked-escalated', 'code': 'G6_E_MISSION_REFUSED', ...}`
- Cause: the size cap (`api.py:92-93`) and the re-read (`mission.py:454-457`) now raise inside `api.allow_execution` (`:459-461`). That is outside the inner `_guarded` (`:462`), so the outer `_guarded` (`:207-211`) returns a bare refusal. At base these refusals came from inside the inner `_guarded`, and the reply kept `assessment`, `merge` and `mission`.
- c45e4f3b passes.
- Why a limit: same outcome (no grant, blocked-escalated, reason stated); lost is the ran review's `assessment.report`, which g6_mission_submit's docstring promises. Lead to rule.

### FU3R1-3 (limit): the awaiting re-read and the grant record are not atomic
- Nodes (`cases/test_fu3r1_grant_atomicity.py`):
  - `::test_a_cancel_between_the_awaiting_reread_and_the_record_leaves_no_grant[cancel]` (`[control]` passes)
  - `::test_a_runtime_failure_after_the_record_leaves_no_grant`
- Failure lines:
  - `the mission was cancelled between the awaiting re-read and the record and refused the submission ('... is cancelled, not active: nothing is waiting'), yet the grant was recorded: ['f61debaf9a20']`
  - `the submission failed before any attempt opened ('[G6_E_JOB_FAILED] ...'); nothing was submitted, yet the grant recorded before it stays`
- Cause: `fresh()` reads the mission (`mission.py:454-457`); `api.py:92-95` then writes `record_evidence` (`coding.py:914-916`) with no lock and no state condition. Afterwards `api.submit_patch` can still refuse, or raise past `_guarded` (sqlite) and fail the job.
- c45e4f3b fails both.
- Why a limit: the FU2R3-3 root, through a narrower window. Closing it needs a conditional record in the mission's transaction, plus grant-and-attempt atomicity.

## 3. Answers

**(a) Grant ordering.**
- The review, confirmation, freshness, re-read and size cap all refuse before the grant.
- After the grant, `api.submit_patch` can still refuse or raise.
- The re-read and the record are not in one lock or transaction, and they race (FU3R1-3).
- The size check reads the same `{"files": ...}` the runtime stores, against the same cap.

**(b) Admission.**
- The entry checks are unchanged: the preflight, `confirmation_pending` and `awaiting`.
- Every state `fresh()` refuses is one the base runtime also refused, after its grant.
- Controls pass at both revisions:
  - awaiting_plan with the real `awaiting` gives an identical NOT_WAITING reply.
  - cancelled is refused before the dialog.
  - unconfirmed gives UNCONFIRMED.
- The success path is unchanged (repair node).
- One field-level difference: FU3R1-2.

**(c) Unreadable live tree.**
- Raising snapshots (git refusal, missing folder, timeout) keep completion, granted digest and disclosure, without "differs" or ABSENT (controls: pass at head, fail at base).
- Matching trees get no disclosure (control).
- Gap: a file the snapshot cannot read gives "differs" (FU3R1-1).
- The disclosure is only in the submit reply (`mission.captured_patch.note`), as at base. Status, evidence and warning cards never carry it.

**(d) Historical replay grants.** Preserved: `coding.py` and `coding_learning.py` are untouched, and the size cap needs both `mission_id` and `files`. Replay only reads grants; `decide allow` records only baseline grants. The lane's replay files pass.

**(e) Regressions at cd2fb1bb.**
- repair 10/10, and fu2r3 (with the lead note), fu2r2, fu2r1, fu4, fu3, fu2, fu1, r1 and r2 all pass.
- r3 fails only its stated limits (attempts, recovery).
- Lane: 16 files pass.
  - `core/test_consent_binding.py` has 10 failures (`G6_E_LOOP_CANNOT_OPEN`). I reran c45e4f3b: same nodes.
  - fu_repair3 skips 3 rows (device stems).
- Lead note 2369dc92 matches its ruling, with two gaps:
  - FU2R3-1 does not assert "never ABSENT" (the repair node does).
  - No node in the range asserts that "could not be read" is absent from a readable tree. My control does.

## 4. Unreproduced suspicions
- The `"not hashed: ..."` submodule sentinel (oversize, time budget) would also read as "differs". Not built: capture refuses nested repositories.
- Before the grant, an unreadable captured file is refused as PATCH_CHANGED: safe, but worded as a change.
- A library call to `api.allow_execution(mission_id=..., files=...)` without `before_record` can grant for a cancelled mission.

## 5. Stopped tests
- None of mine.
- Earlier suites at head:
  - AppContainer cannot read the run folder: 3 skips (r1 `test_step_review.py:149`, r2 `test_learning_review2.py:165`, r3 `test_replay.py:95`).
  - WinError 1314: 2 skips (r2 `:83`, r3 `test_replay.py:107`).
