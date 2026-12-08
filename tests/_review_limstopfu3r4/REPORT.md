# Adversarial review 4 — lim-stop fu3 repair 3

Reviewed range: `0a058f8a..f9e0489b` on `claude/050-lim-stop-fu3`.
Production snapshots: `f9e0489bc244e3b9d876635abf401791b77796bf` and
`99b9396ba4fc77a73fa99510a7e75254f568fbc7`, extracted with `git archive` by `run.py`.
No production changes, commits, network requests, provider/model calls, or Claude/Codex program invocations.
All artifacts and test state are below this review directory. Reviews and identities are synthetic except in the
unmodified-module controls, which replay seeded completed records with model calls explicitly disabled.

## 1. Verdict

**Request changes: one reproduced must-close, with two manifestations.** The counted-write loop handles its immediate
write failures correctly, but bypasses pending stream buffers. This reorders ordinary pending text and can let a
native buffered update-file flush destroy the reply after all descriptor writes succeeded. The latter still publishes
the receipt and the next Stop removes the recovery route.

The native update-file case is a narrow stdout configuration: an update-mode file with binary read-ahead and pending
output. It does not establish that normal hook pipes or ordinary write-only redirected files fail; those controls pass.
The ordering-only case by itself does not violate the narrower claim that every encoded byte reached the OS once.

## 2. Finding

### F1 [P2, must-close]: flushing a bypassed stdout buffer can corrupt an acknowledged JSON reply

Exact primary nodes (relative to this folder):

```text
test_review.py::test_buffered_update_file_flush_cannot_destroy_acknowledged_reply[claude]
test_review.py::test_buffered_update_file_flush_cannot_destroy_acknowledged_reply[codex]
```

Failure: [test_review.py:470](test_review.py#L470), `json.loads(data)`, raises
`JSONDecodeError: Unterminated string starting at: line 1 column 51 (char 50)` on `f9e0489b`.
**Both pass on `99b9396b`.**

Cause: [completion_hook.py:1303](../../src/g6/harness/completion_hook.py#L1303) writes directly to the descriptor
before [completion_hook.py:1307](../../src/g6/harness/completion_hook.py#L1307) flushes the existing stream buffers;
[completion_hook.py:1313](../../src/g6/harness/completion_hook.py#L1313) then publishes unconditionally after that
successful flush. `_StopReply.publish`, at lines 1279–1286, correctly matches the live route but has no knowledge that
the stream's flush just overwrote the JSON closing bytes.

The reproduction uses real `FileIO` / `BufferedRandom` / `TextIOWrapper`, real `os.write`, and real receipt persistence.
The file initially contains 32 spaces; binary read-ahead consumes one byte, then 512 more spaces are pending output.
All preceding output is legal JSON whitespace. Direct descriptor output changes the raw cursor behind `BufferedRandom`'s
back. Its later native flush seeks relative to the changed cursor and overwrites the reply's tail. Before the failing
JSON assertion, the test establishes that the receipt was published, the next Stop omits the old report, and the route
has been removed. This is final-wire corruption with retirement, rather than a text-only sink or an injected failure.

Related nodes, the same cause with an ordinary write-only buffered sink:

```text
test_review.py::test_buffered_text_keeps_its_order_before_descriptor_reply[claude]
test_review.py::test_buffered_text_keeps_its_order_before_descriptor_reply[codex]
```

Failure: [test_review.py:243](test_review.py#L243), `delivered.startswith(prefix)` is false: the JSON reply appears
before the earlier buffered text. Both fail on `f9e0489b` and pass on `99b9396b`. The test also establishes that the
receipt exists and the report bytes occur once. This ordering manifestation alone is a limit of the byte-acceptance
claim, not an additional false-receipt finding.

A repair should synchronize pending stream output before bypassing its buffer, retain the post-write flush, and treat
a failure at either boundary as non-delivery. No repair was applied in this review.

## 3. Answers to (a)–(e)

| Area | Result |
|---|---|
| (a) Writer census | Claude `main` calls `_write_reply` at `completion_hook.py:1329`; Codex `main` calls it at `codex_hooks.py:150`. Codex's accepted Stop shapes preserve the `_StopReply` instance through `translate`, including the saved-report path append. No other production caller of `on_stop` or `_write_reply` was found. The other prints in these entry points are diagnostics on stderr. MCP uses `completion_loop.advance` and returns an envelope via `mcp/review_loop.py`; it does not call `on_stop`, create a Stop handoff receipt, or call `_StopReply.publish`. Its finish-record `delivered` flag is distinct from a Stop handoff receipt; ended reports remain replayable. |
| (b) Loop | One-byte and short descriptor writes complete before flush/receipt. A prefix followed by negative, overlarge, float, bool, string, zero or None counts, EINTR, EAGAIN or BrokenPipeError leaves the route live. A flush exception after all reply bytes were accepted also leaves it live. Existing repair-3 tests additionally pass with real nonblocking pipe backpressure. The pending-buffer defect is F1. No duplication was observed in the ordinary buffered-output test. |
| (c) stdout variants | Closed descriptor: non-delivery and repeat. A wrapper's declared `fileno()` is authoritative: a control whose text `write` targets another file receives the reply only at its declared descriptor, and publishes. This characterizes the trust boundary; no independent descriptor-identity validation is established. Ordinary redirected-file success passes. Update-mode buffered file corruption is F1. There is no attached Windows console; its preserved control is skipped. ASCII-escaped replies avoid relying on a console's Unicode text encoding, but actual console delivery is not established here. |
| (d) Real invocation | Both actual `python -B -P [-u] -m g6.harness.{completion_hook,codex_hooks} stop` command shapes pass using a real stdin pipe and stdout pipe, unchanged production handlers and normalization, seeded completed records, and local opt-out of models. Each writes valid JSON, publishes a receipt, and omits the prior report on invocation two. These four controls precreate state directories to avoid the sandbox ACL issue. Six other real-process controls cover both adapters with buffered pipes, unbuffered pipes and ordinary file redirection, using synthetic reviews. These are hook-Python invocations, not executions of the forbidden `claude` or `codex` programs, nor claims about either host UI showing systemMessage. |
| (e) Concurrency | A Stop paused at its actual flush boundary remains unacknowledged while a second Stop delivers, publishes and is retired by a later Stop. Resuming the first writer does not resurrect the route. Descriptor-backed controls also pass for receipt-lock contention after flush and a prompt writing a newer receipt during flush. Six process-kill controls pause actual descriptor writes, flushes and receipt publication on both adapters; pre-flush deaths retain the report, and post-receipt deaths have complete output. |

## 4. Sink restatements

The following are the **22 observed original-test failures** on `f9e0489b`. None is evidence of a real OS delivery
regression. Sources are preserved unchanged in `originals/`; production still comes from the selected snapshot.

| Original test / parameter family | Nodes | Observed failure | Classification and correct restatement |
|---|---:|---|---|
| review 3 `test_successful_cli_writers_publish_once_and_next_stop_retires[claude,codex]` | 2 | Line 292: empty StringIO output | No OS descriptor. Replace the success sink with a descriptor-backed stream and check OS bytes and receipt. |
| review 3 `test_two_stops_one_paused_before_flush_do_not_resurrect_retired_route` | 1 | Line 153: first Stop never reaches flush | Router has no `fileno()`. Give each thread a real descriptor and pause its actual flush. The new concurrency control passes. |
| review 3 `test_raising_output_keeps_route[{closed,broken_write,partial_then_error,encoding,flush}-{claude,codex}]` | 10 | Line 117: DID NOT RAISE | Unsupported StringIO/closed StringIO, plus an obsolete exception-propagation expectation. Merely adding `fileno()` is insufficient: inject descriptor/flush failures and assert a live route and repeated report, without `pytest.raises`. The text-write encoding injection does not exercise the new ASCII-escaped UTF-8 descriptor writer. |
| repair 1 `test_D_later_stop_retires_stop_produced_handoff` | 1 | Line 208: old-report count is zero | No descriptor on StringIO. Restate the successful writer with a real descriptor; retain its direct-return-is-not-delivery assertions. |
| repair 2 `test_stop_process_death_at_output_boundary_keeps_report[{write,receipt}]` | 2 | Line 112: child never reaches marker | Wrapper has no descriptor, so writing/publication is bypassed. Add `fileno()` and intercept the actual `os.write`, not its unused text `write`. The original flush variant passed, but is also vulnerable to reaching a shutdown flush instead of the intended delivery boundary. All six new boundary controls pass. |
| repair 2 `test_failed_stop_output_keeps_handoff_live[{write,flush}]` | 2 | Line 147: DID NOT RAISE | No descriptor and obsolete exception expectation. Use descriptor/flush failure injection and assert non-delivery/repeat. |
| repair 2 `test_flushed_stop_receipt_missing_produced_for_retires` | 1 | Line 263: empty output | StringIO has no descriptor. Successful descriptor sinks exercise this intended retirement behavior. |
| repair 2 `test_receipt_contention_after_flush_keeps_output_and_live_route` | 1 | Line 290: empty output | StringIO has no descriptor, so the intended flush callback never runs. Descriptor-backed equivalent passes on both surfaces. |
| repair 2 `test_prompt_receipt_written_during_flush_is_not_overwritten` | 1 | Line 308: KeyError `produced_for` | No descriptor, so the prompt callback in flush never runs. Descriptor-backed equivalent passes on both surfaces. |
| repair 2 `test_codex_stop_flush_publishes_receipt` | 1 | Line 325: empty output | StringIO has no descriptor. Real normalized Codex process and descriptor controls publish successfully. |

The new `test_capture_sink_with_and_without_os_descriptor[capsys]` also intentionally fails at line 379:
`json.loads('')` raises JSONDecodeError because capsys supplies no OS descriptor. Its `[capfd]` counterpart passes.
Both pass on `99b9396b`. This supports changing the existing capsys CLI output assertions to capfd or a descriptor-backed
sink; the entire repository's capsys suite was not run. This characterization failure is not F1.

Thus the proposed success-sink restatements are right. Failure tests additionally need their assertions and injection
points updated; text-only sinks should remain useful negative controls for non-delivery, not claimed successes.

## 5. Unreproduced suspicions and coverage limits

- No additional reproduced defect involving malformed counts, partial-write exceptions, EINTR, EAGAIN, flush exceptions,
  normal pipe/file delivery, stale concurrent publication or receipt contention.
- No attached Windows console was available. `test_attached_windows_console_writer` is retained and skipped here.
- The wrapper control proves routing to the declared descriptor. It does not prove that an arbitrary wrapper declares
  the descriptor its caller intended; no blanket claim of descriptor identity checking is made.
- The four native-directory unmodified-module variants are blocked as described below, so their completion is not claimed.
- The lead's outside runs were not consulted or treated as evidence. The stated excluded limits were not re-reported.

## 6. Tests the sandbox stopped, and evidence

These exact nodes fail during setup on **both** named revisions:

```text
test_review.py::test_unmodified_module_cli_replays_saved_reports_over_real_pipe[native_dirs-False-claude]
test_review.py::test_unmodified_module_cli_replays_saved_reports_over_real_pipe[native_dirs-False-codex]
test_review.py::test_unmodified_module_cli_replays_saved_reports_over_real_pipe[native_dirs-True-claude]
test_review.py::test_unmodified_module_cli_replays_saved_reports_over_real_pipe[native_dirs-True-codex]
```

At `test_review.py:411`, `_finish` reaches `completion_record.py:112`, opening `.finish.<uuid>.new` inside a freshly
production-created `mode=0700` state directory, and gets `PermissionError: [Errno 13] Permission denied`.
The tests are retained. The four corresponding `[precreated_dirs-...]` controls pass with unchanged hook processes;
they change only how the test prepares its local state directories. No permission changes or elevation were attempted.

Observed runs:

| Run | Result |
|---|---|
| New review suite, `f9e0489b` | **55 passed, 9 failed, 1 skipped**. Failures: four F1 manifestations, one intentional capsys characterization, four sandbox setup blocks. |
| Focused F1 plus capsys/capfd, `99b9396b` | **6 passed**: all four F1 nodes and both capture controls. |
| Original review-3 / repair-1 / repair-2 / repair-3 tests, `f9e0489b` | **51 passed, 22 failed**, across two invocations; the copied review-3 snapshot-location guard was not used. All 24 repair-3 nodes pass. |
| Original repair-3 tests, `99b9396b` | **24 failed**. Some positive controls intentionally forbid text writes, so this is not a claim of 24 separate old defects. |
| Focused native/precreated module, wrapper and capture comparisons, `99b9396b` | 8 passed, 6 failed: four ACL setup blocks and two intentional changed-routing characterizations. |

Logs/XML are retained locally as `head.log`, `head-results.xml`, `buffered-head.log`, `buffered-head-results.xml`,
`buffered-baseline.log`, `buffered-baseline-results.xml`, `baseline.log`, `baseline-results.xml`,
`repair3-baseline.log` and `repair3-baseline-results.xml`.

Rerun from the repository root:

```powershell
python -B tests/_review_limstopfu3r4/run.py f9e0489b -q --tb=short
python -B tests/_review_limstopfu3r4/run.py 99b9396b -q --tb=short -k 'buffered_update_file or buffered_text or capture_sink'
python -B tests/_review_limstopfu3r4/run.py f9e0489b originals/test_review3.py originals/test_completion_delivery_fu3_repair1.py originals/test_completion_delivery_fu3_repair2.py originals/test_completion_delivery_fu3_repair3.py -q --tb=short -k 'not snapshot_is_named_revision'
```

All new files are inside `tests/_review_limstopfu3r4/`. This repository's existing local exclude rule ignores
`tests/_review_*/`; nothing was staged or committed.
