# Review 2 of research-comp-fu3 (6f21db9d..cd14cb8a, fu3 repair 2)

Rerun: `python tests/_review_rescompfu3r2/run_review.py REV [--suite _review_<dir> | --suite <tests/research name>]`. Production comes from a git-archive snapshot of REV. Each run gets fresh home, config, codex and temp folders under `runs/<n>/`. Limits: 25 s per node, 300 s per file. Owner probes use the real kernel query (`_process_start` is not patched).

## 1. Verdict

**NOT ACCEPTED, narrowly.** There is 1 must-close finding (F1, 6 nodes), a residue of review 1's F7 that the real file system still shows. There is also 1 minor finding that predates this range (F2, 4 nodes). The crash-consistency design itself holds:
- no probe swept a live owner;
- no probe deleted outside `research/scratch`;
- no fd was closed by number or twice;
- every statement-level stop re-raised with its identity.

At cd14cb8a: 117 nodes, 107 pass, 10 fail (F1 and F2).

## 2. Findings

**F1. Racing sweepers count runs another sweeper removed as failures, so doctor reports FAIL (6 nodes). Must-close (small).**
- Test: `test_racing_sweepers_report_no_failure[sweep|doctor-0..2]`. Three real threads sweep 40 dead runs, with real files.
- Failure: `doctor fails because another sweeper removed the same runs: G6_E_RESEARCH_CLEANUP_FAILED: abandoned research scratch could not be swept; escaped=['FileNotFoundError:2', 'FileNotFoundError:3', 'PermissionError:5']`. Sweep: `reported 13 failure(s) ... [(14, 5), (13, 5), (13, 3)]`.
- Every run ends up deleted, yet 12-16 failures are counted.
- Cause: component.py:498-504 counts any non-`FileNotFoundError` from `rmtree` as failed. On Windows, a peer's pending delete gives WinError 5. Doctor then fails on any `failed` (doctor.py:355-358).
- This contradicts the sweep's own contract ("absence is success", component.py:466). It is F7's concern, still live: the replacement `test_concurrent_sweep_absence_is_success` patches `rmtree` and never meets real delete-pending.
- Realistic case: `g6 doctor` while an MCP server's ledger call sweeps. Research itself is unaffected, because ledger calls ignore the counts.
- 6f21db9d: not applicable (no sweep there).
- Fix: after a failed `rmtree`, count failed only if `os.path.lexists(run)` still holds (a short recheck, no lock).

**F2. Cleanup diagnostics relabel the primary failure as a cleanup failure (4 nodes). Minor; predates this range.**
- Test: `test_cleanup_diagnostic_names_only_the_cleanup_failure[refusal|KeyboardInterrupt-python|mcp]`.
- Failure: `research scratch cleanup failed (_Refused)` (or `(KeyboardInterrupt)`), logged and noted beside the true `(PermissionError)` record.
- Cause: component.py:561-563, `_note_cleanup(original, original)` after `_first_cleanup_failure` has already noted the real failure. The result is a duplicate log and a note naming the wrong type.
- 6f21db9d: also fails (pre-existing). Not must-close. The stable code is present.

## 3. Answers

**(a) Owner token.** `test_real_owner_probe_never_sweeps_a_live_owner`, 21 nodes, passes with real OpenProcess:
- kept: self with the same start, the parent process with the same start, an access-denied live process, and an alias pid (own+1);
- swept: a different start on self or the parent, and an absent pid.

The name is the only token, so no token file can be a link. A run that is itself a junction, or a file named like a run, is left alone. Truncated, oversized and zero tokens are left alone (the lead's nodes show this). Start time is the kernel creation FILETIME read from the same handle as the exit code, so no clock is involved. On one host, "provably dead" holds.

**(b) Sweep.**
- `test_sweep_never_reaches_outside_scratch` (12 nodes) passes: junctions inside a dead run (top level and nested) are unlinked, not followed.
- `test_sweep_beside_live_calls_never_touches_them` passes: 25 calls beside a continuous sweeper.
- Racing sweepers: see F1.
- An undeletable dead run never blocks research.

**(c) Stops.** `test_statement_stop_reraises_and_leaves_only_owned_closed_scratch` (64 nodes) passes for KeyboardInterrupt, SystemExit, CancelledError and GeneratorExit at 8 points: run mkdir, open, write, flush, body, after close, before rmtree, and mid-rmtree.
- The first stop keeps its identity.
- The stream closes at most once and rmtree runs at most once.
- Leftovers carry only this process's own token, and no handle stays open after GC.

A stop inside the stream close before it releases the fd keeps the file open while the exception lives (its traceback holds the frame). That is the rule 5 limit, so it is not probed.

**(d) Completions.** `test_one_lookup_gate_and_sweep_per_ledger_call` (8 nodes) passes: valid, extra-field, ill-typed and certificate-missing ledger calls each make exactly 1 lookup, 1 gate and 1 sweep. Non-ledger calls do none (the lead's c2 suite, 62 pass). Dispatch stays one-argument.

**(e) Lead notes.** The restatements reach their seams: the reviewer suites pass at head, and the restated faults fire (each asserts that it was reached). Retirements match the ruling. One exception: F7's replacement is weaker than the real file system (F1). The F1-F6 concerns are moot or covered under the new design.

**(f) Regressions at cd14cb8a.**
- r2 and the lead's fu3_repair2/2c/2c2 suites are green (404, 87+3 skipped, 62).
- r1 has 3 failures and r3/r4 one each. These are stated limits.
- fu1: the stated `test_benign_*` and `test_mcp_exception_*` limits, plus `test_mcp_tool_names_and_invoke_schema_pins`. fu2 fails `test_g6_invoke_registration_pins`. Both fail on `FastMCP.get_tools`, which review 1 showed also fails at 905fd996 (environment).
- fu3 and fu4 fail the same `get_tools` pin.
- fu2r1, fu2r2 and fu2r3 are green apart from retired skips. fu3r1 is 94 skipped, all retired by the ruling.
- I see no new regression.

## 4. Unreproduced suspicions

- The owner token has no host or boot identity. With two machines sharing a G6_HOME on a mapped drive letter (it passes the lexical gate), a live remote owner's pid looks dead locally and its run would be swept. This needs a second host.
- `GetProcessTimes` documents ExitTime as undefined for a running process. component.py:452 treats a non-zero value as dead. In practice the value is 0.
- Python 3.12's Windows `rmtree` walks by path. A run swapped for a junction during the walk could redirect deletion. This needs a racing writer inside G6_HOME.
- A `research/scratch` junction to another folder inside G6_HOME is accepted by `contained`, so the sweep runs there, though only on strictly named dead runs.
- The lexical drive-letter gate refuses every POSIX home, so ledger ops and doctor's research check fail on Linux and macOS. This was the same at 6f21db9d and follows the earlier gate ruling.

## 5. Sandbox-stopped tests

None of mine. Among the prior suites, `test_real_mcp_transport_storage_conflict` (r3, r4) was stopped by the process/socket gate (`ProactorEventLoop ... _ssock`). It is a stated limit.
