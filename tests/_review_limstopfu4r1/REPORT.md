# Adversarial review 1 — lim-stop fu4 build 1

Range: `2c32a2f5..496eda56`, production build `6f92bf6c`, lead notes `496eda56`.
Read both commit messages, the complete range diff, review 4's REPORT.md (including F1 and section 4),
the new 21-node suite, `_write_reply`, `_StopReply.publish`, both entry points, and surrounding Stop routing.

Production was loaded exclusively from `git archive` snapshots:

- `496eda566a42e2bf8127a1317a03d45ea541ff92`
- `2c32a2f516aa545d5f98e27c0f1915945a882792`

`git diff --exit-code f9e0489b 2c32a2f5 -- src` also passed: the baseline production is repair 3.
All new files, snapshots, subprocess state, temporary directories, logs and XML are inside this directory.
No production edits, commits, network requests, model/provider calls, or `claude` / `codex` program executions.
The subprocess controls execute Python hook modules; model programs point at a missing local path, and seeded
unmodified-module controls explicitly opt out of models. Synthetic review fixtures retain real handlers, state,
OS writes and locks. No optional agent fan-out was used.

**1. Verdict**

**Supported within the tested scope; no reproduced must-close. One reproduced custom-stream limit.**
Review 4 F1 is closed for native `TextIOWrapper` / `BufferedWriter` and buffered update-mode files on both adapters.
Ordinary replies again use the text stream with exception propagation. Descriptor-bearing Stop replies preflush,
count writes, postflush, then publish; unavailable descriptors use text output without publishing.

The blanket ordering statement requires a stream whose `flush()` actually drains its pending output. L1 below
demonstrates this qualification with a custom wrapper that violates that stream contract. It also fails on the base;
it is not a newly introduced regression or a reason to replace the native-stream repair.

**2. Finding**

**L1 — limit: a wrapper that returns from flush without draining defeats the unconditional ordering statement.**

| Required field | Evidence |
|---|---|
| Test nodes | `test_review.py::test_noop_wrapper_flush_cannot_reorder_an_acknowledged_reply[claude]` and `[codex]` |
| Failure line | `test_review.py:228`, `assert delivered.startswith(b'earlier text\n')` |
| Cause | `src/g6/harness/completion_hook.py:1311` trusts the preflush return, line 1318 trusts the postflush return, and line 1323 publishes. Neither can establish whether an arbitrary wrapper drained a separate buffer. |
| Head | Both fail on `496eda56`; see `496eda56-noop.log` / `.xml` and `head-new-final.log` / `.xml`. |
| Base | Both fail on `2c32a2f5` (production `f9e0489b`); see `2c32a2f5-noop.log` / `.xml`. |
| Classification | **Limit**, not must-close. Depends on a custom wrapper violating flush's drain contract. |

The test buffers `earlier text\n` in a real `TextIOWrapper` over a real `BufferedWriter`. A wrapper reports that
stream's real descriptor but returns from `flush()` without forwarding it. The actual hook entry point writes
the complete Stop JSON through real `os.write`, publishes a real receipt, and a later Stop retires the route.
Only then does the test drain the hidden native buffer. Final output is JSON first, earlier text second.
The reply's counted bytes themselves arrived; this establishes the ordering limitation, not missing counted bytes.
No blanket assurance about dishonest or incomplete wrappers follows from two successful flush returns.

No other new test failed on the head. Test-authoring mistakes corrected during development are not findings.

**3. Answers to (a)–(e)**

| Area | Result and evidence |
|---|---|
| (a) `_StopReply` / ordinary split | No reproduced plain-dict route that needed a receipt, or lost Codex carrier. `on_stop` returns `_StopReply` when it gathered receipts (`completion_hook.py:972`); deferred/unavailable report cases retain their route. Codex `translate` returns accepted Stop objects unchanged; `handle` appends the saved-report path in place (`codex_hooks.py:113`). New tests check identity for both `systemMessage` and block/reason shapes, publication exactly once, and the next real Stop working with a descriptor-free text sink. Fifteen helper controls check ordinary prompt/tool/session-labeled/plain-Stop/empty dicts, text writes, flushes and write/flush exceptions. The session-labeled case exercises the helper contract, not an invented session dispatch in completion_hook. The 21 build tests additionally exercise both mains and capsys. Missing stdout emits nothing and leaves the route live. |
| (b) Pre-write flush | Native update-file corruption and native buffered-text reordering controls pass on both adapters, while all four copied review-4 F1 nodes fail on the base. New partial-pending-text flush failures emit only that pending prefix, no reply, and retain the report. New real-pipe controls put an ordinary prompt or tool reply, additional buffered whitespace, and a Stop reply on one pipe; both JSON lines remain complete and ordered, and the route retires. Counted-write failure families and post-write flush failures pass after correct timing restatement. A no-op wrapper is L1. |
| (c) fileno fallback | Unsupported/raising fileno produces parseable text and no receipt; fallback write-after-prefix and fallback flush exceptions leave the route live. The descriptor is looked up before preflush, once: a wrapper whose fileno would raise after preflush still delivers through its saved descriptor. This is tested, not described as a second fileno fallback. A declared descriptor different from text write's destination remains authoritative (copied review-4 control passes); no descriptor-identity validation is claimed. Closed-descriptor non-delivery passes. Windows console delivery remains unestablished: no attached console, retained test skipped. |
| (d) Real invocations | Six copied real-process controls (both adapters × buffered pipe, unbuffered pipe, redirected file) pass. Four precreated-directory controls run actual `python -B -P [-u] -m g6.harness.{completion_hook,codex_hooks} stop`, with no hook-process monkeypatches and seeded completed records: complete parseable output, first Stop publishes, second omits the old report and removes the route. Their four native-directory counterparts are setup-blocked below. This establishes Python hook behavior, not either host UI displaying a message. |
| (e) Concurrency | New controls pause a first Stop at preflush, postflush, and immediately before publish. A second Stop publishes and a later Stop retires; resuming the first never resurrects the route. Both surfaces pass. New prompt races at both flushes preserve the newer prompt receipt. Review-local post-write receipt-lock contention, prompt races and killed-process boundaries pass. Shared-destination atomicity between simultaneous writers is not established by these controls; the overlapping Stops use separate output destinations as separate hook invocations do. |

Relevant new nodes are `test_ordinary_stream_contract`, `test_missing_stdout_never_publishes`,
`test_fileno_fallback_cannot_publish`, `test_partial_pending_text_flush_failure_writes_no_reply`,
`test_fileno_not_requeried_after_preflush`, `test_ordinary_then_stop_on_one_real_pipe`,
`test_concurrent_stop_does_not_resurrect`, `test_codex_translation_preserves_receipt_carrier`,
`test_prompt_receipt_at_either_flush_is_preserved`, and `test_main_publishes_once_then_plain_stop_is_text`.

**4. Restatement audit**

All ten applied lead-note restatements keep their **delivery/state intent**. They deliberately do not retain obsolete
Stop text-stream exception-propagation assertions. That is consistent with the stated ruling; ordinary reply
exception propagation has separate positive checks. Replacing encoding-failure injection with an invalid descriptor
count no longer tests text encoding failure on Stop, which is appropriate for its ASCII-escaped descriptor writer.

| Applied test | Intent retained |
|---|---|
| Review 3 `test_raising_output_keeps_route` | Yes. Invalid descriptor, broken write, partial actual bytes then error, invalid count, and post-write flush failure all retain an unproduced route and repeat its report on both surfaces. |
| Review 3 `test_two_stops_one_paused_before_flush_do_not_resurrect_retired_route` | Yes. Flush 2 is explicitly the post-write pause; no receipt while paused, second writer publishes, later Stop retires, resumed writer cannot resurrect. Both real output files are parsed. |
| Review 3 `test_successful_cli_writers_publish_once_and_next_stop_retires` | Yes. Real files replace StringIO, first JSON carries the report and receipt, second output omits it, route is gone. |
| Repair 1 `test_D_later_stop_retires_stop_produced_handoff` | Yes. Direct `on_stop` still proves no receipt before output. Descriptor-backed CLI output carries exactly one old report, and later Stop retirement remains checked. |
| Repair 2 `test_stop_process_death_at_output_boundary_keeps_report` | Yes. Write intercept is the actual `os.write`; flush intercept is flush 2; receipt pause remains after persisted replacement. Write/flush deaths retain the route, receipt case requires output and later retirement. |
| Repair 2 `test_failed_stop_output_keeps_handoff_live` | Yes. Actual descriptor-write failure or failure after descriptor output, followed by no receipt and repeated report. Stop's swallowed exceptions are intentional. |
| Repair 2 `test_flushed_stop_receipt_missing_produced_for_retires` | Yes. Parses real OS output, requires sequence and absence of `produced_for`, then retirement. |
| Repair 2 `test_receipt_contention_after_flush_keeps_output_and_live_route` | Yes. Flush 2 parses actual wire before taking the real receipt lock; output survives, receipt absent, next Stop repeats. |
| Repair 2 `test_prompt_receipt_written_during_flush_is_not_overwritten` | Yes. Prompt executes at flush 2 after parsing wire; its `produced_for` and same-prompt replay checks remain. |
| Repair 2 `test_codex_stop_flush_publishes_receipt` | Yes. Real adapter/translation/writer with isolated normalization; real file output and next-Stop retirement remain checked. Separate controls cover real normalization. |

Observed applied-suite results: review 3 **24 passed** across a 23-node run plus its snapshot guard;
repair 1 **10 passed**; repair 2 **16 passed**. All were run against the named head snapshot.

Every pending flush-timing restatement is right **when it preserves the old after-bytes assertions at flush 2 and
allows the new synchronization flush first**. None of the observed failures below is a real delivery defect.
Unchanged copies remain in this directory; generated `test_restated_*.py` files are separate review-local experiments,
not applied changes to the source suites. `prepare_restated.py` records their exact changes.

| Not-applied test family | Observed head failure / interpretation | Correct restatement |
|---|---|---|
| Repair 3 `test_short_descriptor_writes_complete_before_receipt` | 2 failures, original line 90. Flush callback tries to parse an empty wire during preflush; its exception is swallowed as non-delivery, correctly leaving the route live. | Run complete-byte and pre-receipt checks on post-write flush. Keep short-count interception and final parse/retirement assertions. |
| Repair 3 `test_complete_reply_reaches_os_before_flush_and_receipt` | 2 failures, original line 229. Same first-flush assumption. | Move its output assertions to post-write flush; preserve final output and receipt checks. |
| Review 4 `test_uncertain_descriptor_delivery_never_publishes[flush-*]` | 2 failures, original line 123. Failure now happens before any reply; its final expectation of complete output is obsolete. Route-live checks pass. | Distinguish preflush failure (no reply) and postflush failure (complete bytes, no receipt). New tests cover preflush; the timing-restated test covers postflush. |
| Review 4 `test_descriptor_counts_complete_reply_and_flush_before_receipt` | 6 failures, original line 148 via helper line 71. Empty-wire assertion in preflush prevents writing. | Defer output-dependent callback to flush 2; keep byte chunks 1/7/100000 and receipt checks. |
| Review 4 `test_two_stops_paused_at_flush_do_not_resurrect_retired_handoff` | 1 failure, original line 222: four flushes rather than two. The concurrent retirement behavior itself completes. | Pause/count post-write flushes for the old scenario; allow synchronization flushes. New tests independently cover both boundaries. |
| Review 4 `test_descriptor_receipt_contention_after_flush_keeps_route_live` | **No failure, but a vacuous pass.** Its first-flush assertion at line 273 raises before acquiring the intended lock. `_write_reply` swallows that exception and route-live assertions pass. This pass is not contention evidence. | Execute output assertion and lock acquisition at flush 2. The restated control reaches actual contention and passes. |
| Review 4 `test_prompt_receipt_updated_during_descriptor_flush_is_preserved` | 2 failures, original line 299: callback list is empty because first-flush wire assertion fails before prompt execution. | Execute prompt at post-write flush; retain exact newer receipt and replay checks. |
| Review 4 `test_killed_process_at_descriptor_boundary_preserves_delivery_state[flush-*]` | 2 failures, original line 361: killed during preflush, so output is empty. Correctly no receipt. | Pause flush 2 for the after-bytes death scenario; keep its complete-wire and live-route assertions. |

Review-local timing-restated runs: **4/4 repair-3 nodes pass**, and **41/41 review-4 selected nodes pass** (all count,
failure, contention, prompt race, concurrency and process-death variants, including unchanged controls in those families).

**5. Unreproduced suspicions / bounds**

- No additional reproduced native buffered-stream, ordinary-reply, receipt-carrier, fallback, counted-write,
  postflush, stale-publication or normal redirected-file/pipe defect.
- Windows console behavior is not established here; the exact attached-console control is retained and skipped.
- An arbitrary wrapper can declare another destination's descriptor. The passing characterization routes output to
  the declared descriptor; it cannot establish caller intent or validate descriptor identity. L1 separately covers
  a non-draining flush. Neither permits a blanket assertion about arbitrary stream wrappers.
- Concurrent shared-output interleaving was not established either way. The tested concurrency concerns retained
  receipt state with per-invocation outputs, plus sequential ordinary/Stop ordering on one real pipe.
- The two pre-existing failures supplied in the brief were not relabeled as build findings or used as new evidence.
  The four explicitly excluded historical limits were not re-reported.

**6. Tests the sandbox stopped and reproducibility**

These four nodes in `test_prior_review4.py` fail during setup on **both named revisions**:

```text
test_unmodified_module_cli_replays_saved_reports_over_real_pipe[native_dirs-False-claude]
test_unmodified_module_cli_replays_saved_reports_over_real_pipe[native_dirs-False-codex]
test_unmodified_module_cli_replays_saved_reports_over_real_pipe[native_dirs-True-claude]
test_unmodified_module_cli_replays_saved_reports_over_real_pipe[native_dirs-True-codex]
```

Failure: copied test line 411 → `completion_record.py:112`, opening `.finish.<uuid>.new` in a production-created
mode-0700 state directory, `PermissionError: [Errno 13] Permission denied`. No permissions were changed and no
elevation attempted. The four corresponding precreated-directory controls pass with unchanged hook processes.
The setup-blocked tests are retained. No new-test node was sandbox-blocked.

| Local run | Observed result |
|---|---|
| Final new tests, head | **50 passed, 2 failed** (L1), `head-new-final.log` / `.xml` |
| L1 only, each revision | **2 failed** on each; `496eda56-noop.*`, `2c32a2f5-noop.*` |
| Build's fu4 tests, head | **21 passed**, `head-fu4.*` |
| Copied review 3, head | **23 passed**, plus snapshot guard **1 passed**; `head-prior3.*`, `head-prior3-guard.log` |
| Copied repair 1 / repair 2, head | **10 passed / 16 passed**, `head-repair1.*`, `head-repair2.*` |
| Copied repair 3, head | **20 passed, 4 timing failures**, `head-repair3.*` |
| Copied review 4, head | **47 passed, 13 timing failures, 4 setup blocks, 1 skipped**, `head-prior4.*` |
| Copied review 4, base, focused | **4 passed, 4 F1 failures, 4 setup blocks**, `base-prior4.*`; four passing nodes are precreated module controls |
| Review-local timing restatements, head | **4 passed / 41 passed**, `head-restated3.*`, `head-restated4.*` |

Earlier exploratory `head-new.*`, `base-new.*` and `base-added.*` logs precede the final L1 assertion/name.
Use `head-new-final.*` and the two focused `*-noop.*` logs for the final new suite and finding.

Rerun from repository root, one test file per process:

```powershell
python -B tests/_review_limstopfu4r1/run.py 496eda56 -q --tb=short
python -B tests/_review_limstopfu4r1/run.py 2c32a2f5 -q --tb=short -k noop_wrapper
python -B tests/_review_limstopfu4r1/run.py 496eda56 test_completion_delivery_fu4.py -q
python -B tests/_review_limstopfu4r1/run.py 496eda56 test_prior_review3.py -q
python -B tests/_review_limstopfu4r1/run.py 496eda56 test_completion_delivery_fu3_repair1.py -q
python -B tests/_review_limstopfu4r1/run.py 496eda56 test_completion_delivery_fu3_repair2.py -q
python -B tests/_review_limstopfu4r1/run.py 496eda56 test_completion_delivery_fu3_repair3.py -q
python -B tests/_review_limstopfu4r1/run.py 496eda56 test_prior_review4.py -q
python -B tests/_review_limstopfu4r1/prepare_restated.py
python -B tests/_review_limstopfu4r1/run.py 496eda56 test_restated_repair3.py -q -k 'short_descriptor or complete_reply'
python -B tests/_review_limstopfu4r1/run.py 496eda56 test_restated_review4.py -q -k 'uncertain_descriptor or descriptor_counts or two_stops_paused or descriptor_receipt_contention or prompt_receipt_updated or killed_process'
```

The existing repository exclusion hides `tests/_review_*/` from ordinary git status. Nothing was staged or committed.
