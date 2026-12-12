# Review 1 of claude/050-w2b-p2-fu4 at c7e497ec (base 3fa3b16a)

## 1. Verdict

NOT READY. Two findings, each with a failing test: F1 is a regression that repair 1 brings in (N1). F2 is a gap in N2 that repair 1 leaves open. I found nothing in L4 or the lead note that weakens a guarantee. Rerun with `python tests/_review_w2bp2fu4r1/run_review.py --rev REV tests/_review_w2bp2fu4r1/test_review.py -q --tb=line`. At c7e497ec: 5 failed, 3 passed. At 3fa3b16a: 6 failed, 2 passed.

## 2. Findings

### F1 (must-close): N1 lets an earlier unlinked decision void every later direct review in the same invocation
- Node: `tests/_review_w2bp2fu4r1/test_review.py::test_n1_unlinked_earlier_own_decision_does_not_void_next_review[python|mcp]`
- Failure at c7e497ec: `test_review.py:71: AssertionError: second review never linked` (both doors).
- Cause: `src/g6/harness/session_frame.py:499-511`, in particular line 508. On the direct path, every own `mode_selected` that no same-phase `review_invoked` links is kept out of the opening baseline. That includes decisions from earlier, finished reviews in the same invocation that never linked: a refused PROVISIONAL label, a late discard, or a crash before the link. `_fresh_mode` (trained_route.py:201) then finds 2 fresh decisions, so `_recorded` and `_mode_is_current` both fail. Every later direct review in that invocation falls to slow/not_recorded and writes no `review_invoked`. The failure is closed, but it never recovers, and an earlier review's decision is wrongly counted as this review's (question (a)).
- At 3fa3b16a: pass (both doors).
- Proposed fix: decide ownership by when the read happened, not by link status. Take a baseline before `_cold_events` (for example, compare it with a second read) instead of treating every unlinked own decision as in-window.

### F2 (must-close for counters and ceilings; limit for `complete`): ill-formed review meter rows still count as effective
- Node: `tests/_review_w2bp2fu4r1/test_review.py::test_n2_ill_formed_review_meter_row_is_unreadable[missing-requests|missing-max_seconds|str-complete]`
- Failure at c7e497ec: `test_review.py:56: AssertionError: ('forged row read as effective', 'requests')`. The same failure occurs for `max_seconds` and `complete`.
- Cause: `src/g6/harness/session_frame.py:420-424`. The check runs only `if field in event.data`. A review snapshot with a missing required `U` or `N` field, or a non-bool `complete`, is returned as an effective reading with status None. Repair 1's control cases pass at head: bool, negative and string values all read unreadable.
- At 3fa3b16a: fail (all 6 cases fail there).

## 3. Answers (a)-(f)

(a) Another invocation's decision cannot be claimed. A decision is "own" only when `session_id` and `invocation_id` both match, and a direct Review with `invocation_id=None` gets a fresh uuid. A decision of the same invocation that is appended during the read stays in the window and fails closed, so it is not lost silently. However, an earlier unlinked own decision is claimed (F1). Phase is checked only on `review_invoked`, never on `mode_selected`. A nested review in a different phase is therefore not linked either; I did not test this.

(b) list, bool, negative and string counters and ceilings now read unreadable. Missing fields and a non-bool `complete` still read effective (F2). A dict value cannot be tested: `record.append` refuses it. An int `meter_id` row is silently dropped: it is never effective, and the status stays None.

(c) In self_view, `_reduce` reads review snapshots only through `effective_review_meters`, and the session-scope `_budget` branch is limited to `scope == "session"`. A grep of src for `scope == "review"` outside session_frame and self_view finds only writers (shared_budget). I found no reader that bypasses it.

(d) Repair 1's tests check that the reply's mode_route is slow/not_recorded on the truncated-chain and discard paths. The view's `mode` is "unknown" whenever no effective reading exists. I added no further test for this.

(e) The 5 restated fixtures contain `mode_selected` with no review budget snapshot. Under the new rule ("decisions are proposals; only effective readings say what ran"), "unknown" is consistent with the rule and hides no reading. It is still a change in meaning: the view no longer reports a mode that a non-review selector chose. I did not reproduce the 3 CONTROLS against a pick-oldest mutant.

(f) I found no test that was weakened beyond the restated pins and digests listed in the lead note.

## 4. Unreproduced suspicions
- `self_view._reduce` (self_view.py:266-296) now opens `ProjectRecord(event.project)` from G6_HOME. The view therefore depends on the disk as well as the events passed to it. It also reads each run's whole chain, outside the 2000-entry window, once for every distinct binding.
- A newer review snapshot that is not effective, for example from a run with an unreadable chain, resets `mode` to "unknown" even when an older effective reading exists.

## 5. Tests the sandbox stopped
None.
