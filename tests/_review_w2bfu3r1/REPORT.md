1. **Verdict: changes required.**

Reviewed the whole branch at `5a1b1c3f`, including both commit messages and the complete `4ba3c13d..5a1b1c3f` diff. Three must-close gaps in the stated guarantees are reproduced by six new test nodes. All six also fail on `dd54eff4` and `4ba3c13d`: these are pre-existing whole-branch defects, not newly introduced regressions. The known primary-ledger/cap-refused regression and the stated limits are not findings here.

Reproduce, from the worktree root:

```powershell
python -B tests/_review_w2bfu3r1/run.py 5a1b1c3f
python -B tests/_review_w2bfu3r1/run.py dd54eff4
python -B tests/_review_w2bfu3r1/run.py 4ba3c13d
```

The runner archives the named revision, imports its production code, and copies only these new tests into that snapshot. Archives, temporary directories, G6 state and output remain under this review directory. No network, model calls, host programs, production edits or commits were used.

Final runs: `5a1b1c3f-9c8883/result.txt`, `dd54eff4-44270b/result.txt`, `4ba3c13d-47efdc/result.txt`: **6 failed each**, with no sandbox denial in these reproductions.

2. **Findings.** All test node paths below are relative to `tests/_review_w2bfu3r1/`; production line numbers refer to `5a1b1c3f`.

| Finding | Test node and failure line | Cause | dd54eff4 | 4ba3c13d | Disposition |
|---|---|---|---|---|---|
| F1: authentic older recovery sets refund a later confirmed send | `test_replay.py::test_replayed_prior_attempt_cannot_refund_confirmed_send[checkpoint]`, line 87; same node `[start]`, line 87 | `src/g6/harness/question_transport.py:119`, `:149`, `:181`: the primary supplies a stable record id, while current owner/generation checks rely entirely on replayable sidecars | Both fail | Both fail | P1, must-close |
| F2: malformed intent metadata is admitted before destructive recovery | `test_malformed.py::test_malformed_intent_is_refused_without_refund[partial_boundary]`, line 37; same node `[version_bool]` and `[version_float]`, line 37 | `src/g6/harness/question_transport.py:175` checks only that boundary is a dictionary; `:162` uses equality without requiring an integer version. `:457` restores before `:382` consumes the incomplete attribution | All three fail | All three fail | P2, must-close |
| F3: Stop emits a control event after a recovery refusal | `test_stop_refusal.py::test_stop_recovery_refusal_writes_no_control_event`, line 41 | `src/g6/harness/control.py:621` discards the dispatch result; `:593` then treats the still-pending request as an ordinary deferral and calls `finish(False)` | Fails | Fails; dispatch's result is the older `unavailable` spelling | P2, must-close under claim 3's no-event contract |

**F1 detail.** Capture authentic sidecars from a real checkpoint preparation or failed worker start. Recover that attempt normally, complete a later send, then reinstall only the captured sidecars at their original absolute path. No primary bytes, owner, nonce or ledger identity are fabricated. Three opens return `[1, 1, 1]` instead of `[2, 2, 2]`, overwrite the later primary, and consume the replayed evidence. Both variants use real workflow event records. Path/record identity establishes the ledger, but does not establish that this is its current attempt. The existing old-intent replay tests retain the newer `.state`; these probes replay the old `.state` as well.

**F2 detail.** Start with a genuine unconfirmed start and corrupt only non-owner intent metadata. With `boundary={}`, disk-only recovery restores the primary and advances the intent to `restored`, then raises `KeyError: 'project'` rather than returning `question_recovery_refused`. The malformed set has already changed and cannot complete cancellation through that attribution. With `version=true` or `version=1.0`, dispatch instead recovers the malformed intent, deletes its intent/backup/marker, writes three events and calls transport once. These are two missing schema checks in the same admission gate; neither touches owner or ledger identity.

**F3 detail.** A genuine unconfirmed intent with malformed `owner=null` is explicitly refused by recovery. The real `loop.advance` / Stop / selection / dispatch path preserves question artifacts and makes no transport call, but still appends `control_decision(action='defer')`. This is an event added on refusal, not a lost cap-refused event. The test stands in for the review producing the pending decision and its event sink, as the existing `pending_stop` integration tests do. It exercises the real Stop and dispatch logic. Repair 1's dispatch-level no-event tests do not reach this outer fallback.

3. **Answers to (a)-(g).**

| Item | Answer |
|---|---|
| (a) Single gate | No additional production recovery-file I/O bypass was found. The inventory tests pass, and owner plus path/record identities are checked together. The gate is nevertheless insufficient: F1 lacks freshness against the primary, and F2 admits malformed metadata. |
| (b) Foreign/copy/replay/refusal effects | Different-ledger foreign-copy tests pass. Same-ledger older complete recovery sets are applied (F1). Malformed evidence mutates, deletes, emits events and sends (F2). A genuine refusal also emits an outer Stop event (F3). |
| (c) Legitimate own recovery | No new owned crash-cut stranding was reproduced. The required repair-1 suite plus the two named owner/ledger-edge files passed all 45 nodes, including before/after durable-write cuts for start, confirmed start, checkpoint and rollback. This supports those tested cuts, not every possible failure sequence. |
| (d) Malformed vs legacy | Partial/wrong-type/null state owners are refused, checkpoint included. Ordinary unowned legacy attempts pass. Legacy crash evidence is retained and the operator instruction is present. F2 concerns other malformed intent fields, not misclassification of a malformed owner as legacy. |
| (e) Audit trail | No new lost pre-fu3 audit event beyond the excluded primary-ledger case was reproduced. Cancellation/retry controls pass. F2 and F3 instead add events on evidence that should refuse; F1 silently changes the ledger without a new event. Sandbox blocks some full hook coverage. |
| (f) Lead-note restatements | The 19 earlier-file restatements retain their safety assertions: decoded backup bytes plus identity, expected primary record id, retargeted restoration faults and retry controls, unchanged foreign evidence/no send/no event, and the explicitly ruled next-open restore. No independent test-weakening finding was reproduced. Their replay coverage still omits replaying the earlier `.state` with the other artifacts (F1), and their refusal coverage misses the outer Stop event (F3). |
| (g) Prior protected rows | 216 tests passed in the broader regression run (53 excluded by `-k 'not every and not each'`); the separate required run passed 45. No additional regression is claimed from prior tests. Full hook/review coverage remains limited by the sandbox; stated-limit failures are excluded. |

Required passing run:

```powershell
python -B tests/_review_w2bfu3r1/run.py 5a1b1c3f --targets tests/harness/test_stop_ask_fu3_repair1.py tests/_review_w2bfu2r3/test_owner_edges.py tests/_review_w2bfu2r4/test_ledger_edges.py
```

Its output is `5a1b1c3f-496c0f/result.txt`: 45 passed in 283.45 seconds.

4. **Unreproduced suspicions.** None reported as findings. Unexecuted failure combinations and sandbox-blocked integration paths remain coverage limitations, not asserted defects.

5. **Tests the sandbox stopped.** None of the six new reproduction nodes was blocked. The broad run (`5a1b1c3f-77c59b/result.txt`) ended with 216 passed, 10 failed, 33 setup errors, 53 deselected. Two body failures match stated limits (re-entrant status read and reply-validation deadline). The remaining eight body failures carry access-denial evidence; the 33 setup errors stop at the common `rig` assertion that the workflow frame could not bind. The dedicated sandbox diagnostic records `WinError 5` creating temporary Git hooks, consistent with those frame-setup errors. Answer-file and prompt-directory writes also hit permission denials. No permissions were changed and no blocked test was removed.

`sandbox_nodes.txt` names all eight access-denial body failures and all 33 frame-setup errors, and separately names the two stated-limit body failures. The complete trace and original tests are retained in the archived run.
