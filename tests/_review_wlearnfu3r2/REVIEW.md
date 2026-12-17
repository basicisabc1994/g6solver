# Review wlearn-fu3 2 (claude/050-wire-learn-fu3, be5117e2..774526e4)

Rerun: `python tests/_review_wlearnfu3r2/run_review.py REV [--suite=fu3r2|fu3r1|repair|fu2r3|...|lane|r1|r2|r3] [--only=NAME]`. It works from a `git archive` snapshot of REV, runs one process per file with fresh homes, and uses no host or model. `repair` runs REV's fu3_repair1 and fu3_repair2.

## 1. Verdict

**No must-close findings.** FU3R1-1 and FU3R1-2 are closed for every path I could build. There are two limit findings, and both also fail at be5117e2.

## 2. Findings

### FU3R2-1 (limit): the LIMIT text names only a cancel, but the same window also leaves a grant on a mission that stays open
- Node: `cases/test_fu3r2_grant_window.py::test_a_unit_taken_between_the_reread_and_the_record_leaves_no_grant[taken]`. `[control]` passes.
- Failure line: `a concurrent submission took the unit after the re-read; this submission was refused ("[G6_E_MISSION_REFUSED] unit 'patch' is not waiting for the chat (...taken...)") and the mission stays open ('awaiting_plan'), yet the grant was recorded (['f61debaf9a20']); a retry of the same patch now asks the person nothing (['mission_id'])`
- Cause: `before_record`'s re-read (`mission.py:454-461`) and the unconditional record (`api.py:94` -> `coding.allow_execution`) do not share a transaction. The runtime then refuses at `runtime.py:497-499`, and `submission_execution` (`mission.py:303-304`) finds the leftover grant.
- be5117e2: fails the same way.
- Why a limit: it has the root of the accepted FU3R1-3. The text is what is incomplete:
  - `limit-wlearn-fu3r1-grant-state-atomicity` names only "cancelling" and describes only a cancelled mission.
  - `limit-wlearn-fu3r1-grant-withdrawal` names a runtime *failure*. Its evidence is an exception that escapes `_guarded`, not a guarded refusal.
  - Neither line says that a concurrent submission (or any change of state other than a cancel) leaves a grant on an open mission. That grant lets a retry of the never-submitted patch skip the dialog.
  - Suggestion: widen the first line's trigger to "any state change", and carry the open-mission consequence over from the second line.
- In the Rig, the unit take is simulated: the `awaiting` and `submit` stand-ins follow `runtime._written`'s unit check.

### FU3R2-2 (limit): a captured file that is only unreadable at `before_record` is refused as "changed"
- Node: `cases/test_fu3r2_refusal_replies.py::test_a_captured_file_unreadable_before_the_record_is_not_called_a_change`
- Failure line: `the captured file was only unreadable when the grant re-read the tree (its bytes are the captured ones), yet the refusal says the tree changed: '[G6_E_MISSION_REFUSED] The working tree changed after its patch was captured. ...'`
- Cause: `repo_tests._digest` returns `"unreadable"` (`repo_tests.py:2877-2878`), and `fresh()` compares digests (`mission.py:455-456`). The same holds for `:406`, `:414`, `:438` and `:495`.
- be5117e2: fails the same way.
- Why a limit: the error is in the safe direction. Nothing is granted or submitted, and the review and mission are kept. The 12-11 ruling's disclosure is about the completed submission. The lead should rule whether "never differs" also covers refusal wording before the grant.

## 3. Answers

**(a) FU3R1-1.**
- The kinds that raise all complete as qualified-draft. Each keeps the granted digest and gets the disclosure, with no "differs" and no ABSENT. Kinds covered:
  - A real missing folder: the person's folder is renamed after the grant.
  - git refusal, OSError and timeout (review 1's controls).
- A permission error gets the disclosure. Review 1's two nodes cover it, including a real deny ACE.
- A file that vanishes for one open does not say "differs" (my control). A file that really is gone reads "" on its second listing, so "differs" is true there.
- Oversize and timeout on regular files do not arise: `_digest` has no cap, and git timeouts raise.
- The other sentinel, `"not hashed: ..."` (submodule folders), would read as "differs". I built a gitlink fixture, but mission creation refuses it ("the repository holds a submodule"). This is not reachable.
- Matching trees get no disclosure (review 1's control).
- The disclosure is only in the submit reply. Status, evidence and warning card carry neither the disclosure nor "differs".

**(b) FU3R1-2.** These refusals now keep `assessment` (with the report), keep `mission` (blocked-escalated, with its refusal) and add no `captured_patch`:
- size cap
- cancel during the review
- a dialog binding that no longer matches (NotConfirmed)
- a tree edited before the record (`fresh` PATCH_CHANGED)

They pass at head and fail at be5117e2. One field-level difference: the top level has no `code` (it is in `mission.code`). That is the shape c45e4f3b gave runtime refusals.

Not kept, unchanged since c45e4f3b:
- The PATCH_CHANGED check right after the review (`mission.py:438`). Defensible, because the review may describe a tree that changed.
- Exceptions outside `_guarded`'s types: the job fails, which is the evidence for `limit-...-withdrawal`.

**(c) LIMIT lines.**
- Both are true as written. The evidence node ids match, and the nodes are strict xfail with no XPASS.
- The leftover grant passes `coding.execution_allowed(..., mission_id)`. That check is used by `submission_execution` (no dialog on a retry) and by `coding_learning._replay` (learned probes for that exact snapshot plus patch).
- One unstated detail: on a cancel the reply still carries `captured_patch` ("Results describe the granted captured patch.").
- Incomplete: FU3R2-1. Same root, so not new as a defect, but the text does not cover it.

**(d) Admission.**
- The entry checks (preflight, `confirmation_pending`, `awaiting`) and the logic of `fresh()` are unchanged. abdf4198 only moves the grant into the inner guard.
- Review 1's admission controls pass at head: awaiting_plan with the real `awaiting`, cancelled before the dialog, and unconfirmed.
- Historical replay is untouched: `coding.py` and `coding_learning.py` are not in the diff. The lane's replay files pass.

**(e) Regressions at 774526e4.**
- fu3r1: grant_atomicity has 1 passed and 2 xfailed, and every other file passes.
- repair1 passes 10/10 and repair2 6/6.
- fu2r3, fu2r2, fu2r1, fu4, fu3, fu2, fu1, r1 and r2 all pass.
- r3 fails only its stated limits (attempts, recovery).
- Lane: 16 files pass. `core/test_consent_binding.py` has the same 10 failures that review 1 saw at base.

## 4. Unreproduced suspicions
- The `"not hashed: "` sentinel being treated as "differs" (above). It is unreachable while creation refuses submodules.
- A snapshot entry that is already `"unreadable"` when captured would get the disclosure even when the trees match. I found no way to capture one: unreadable changed files are refused.
- The closing read's `except Exception` absorbs `ExecutionInterrupted` (an operator stop) after the submission. I did not build this.

## 5. Stopped tests
- None of mine.
- Earlier suites:
  - AppContainer cannot read the run folder: 3 skips (r1 `test_step_review.py:149`, r2 `test_learning_review2.py:165`, r3 `test_replay.py:95`).
  - WinError 1314: 2 skips (r2 `:83`, r3 `test_replay.py:107`).
