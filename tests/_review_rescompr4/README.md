# Research component adversarial review 4 (final lane review)

1. **Verdict: three reproduced must-close findings; do not sign off this lane.**

Reviewed `40f46a730df442a6e968a1610e1aeaca0c80f9ea..cbf77c975ea85ca33afb9f1aa91ddba3177def44`
on 2026-12-09, including the three commit messages, the complete requested
production changes, review 3's report/harness, the three repair test files,
`src/g6/research/component.py`, and `src/g6/context/redact.py`.

Repair 3 closes all 508 product probes from review 3 and its own 54 tests pass.
It introduces a failure while formatting a scratch refusal when home lookup is
unavailable. Two inherited gaps remain: path-bearing inputs are echoed in
ordinary research refusals, and cancellation before fdopen acquires ownership
leaks a descriptor and leaves scratch on Windows. These are findings from new,
executed tests, not deductions from reading or re-reported prior-review nodes.

All created/edited files are under `tests/_review_rescompr4/`. No production or
earlier-review files were edited, and no commits, network requests, model calls,
Codex/Claude program execution, or agent fan-out occurred. Scope exception:
at setup, the reviewer read one installed `using-superpowers/SKILL.md` under the
real `~/.codex` before applying the explicit no-read restriction. That was an
instruction breach; no further real `~/.codex` or `~/.claude` reads occurred.

Run from the worktree root:

```powershell
python tests/_review_rescompr4/run_review.py cbf77c97 -q --tb=short -rP
python tests/_review_rescompr4/run_review.py 40f46a73 -q --tb=short
python tests/_review_rescompr4/run_review.py cbf77c97 --prior3 -q --tb=short
python tests/_review_rescompr4/run_review.py cbf77c97 --prior2 -q --tb=short
python tests/_review_rescompr4/run_review.py cbf77c97 --prior1 -q --tb=short -k 'not underlying and not scratch_link_swap'
python tests/_review_rescompr4/run_review.py cbf77c97 --shipped -q --tb=short -k 'not mcp and not describe_lists'
python tests/_review_rescompr4/run_review.py cbf77c97 --repair3 -q --tb=short
```

`run_review.py` resolves the named commit and archives its tracked `src`, `tests`
and `pyproject.toml` into a revision-specific directory here. Custom tests assert
the imported `g6` resides in that snapshot. All archives, homes, temp files,
snapshots and output logs stay here; bytecode and pytest's cache are disabled.
Ordinary mkdir temp fixtures avoid pytest's private-temp ACL operation. Test
guards reject child programs and socket connections; provider selection returns
NoModel and host lookup is disabled. G6_CODEX/G6_CLAUDE point to a missing program;
HOME, USERPROFILE, CODEX_HOME and CLAUDE_CONFIG_DIR point under this directory.
The explicitly deferred registry listing is modeled as in the shipped tests.

| Run | Product failures | Passed | Guard stops | Other |
| --- | ---: | ---: | ---: | --- |
| New review 4 probes, `cbf77c97` | 30 | 86 | 1 | pytest reports 31 failed |
| New review 4 probes, `40f46a73` | 70 | 46 | 1 | pytest reports 71 failed |
| Unchanged review 3, `cbf77c97` | 0 | 508 | 1 | full transport guard |
| Unchanged review 2, `cbf77c97` | 0 | 99 | 0 | |
| In-scope unchanged review 1, `cbf77c97` | 0 | 20 | 0 | 3 owner-excluded nodes deselected |
| Shipped Python selection, `cbf77c97` | 0 | 169 | 0 | 164 deselected, 1 expected deferred-registry xfail |
| Repair 3 alone, both handler doors, `cbf77c97` | 0 | 54 | 0 | |

Logs: `run-{cbf77c97,40f46a73}/custom-output.txt` and
`run-cbf77c97/{prior1,prior2,prior3,shipped,repair3}-output.txt`.
Ruff passes for all three new Python files. Git's existing local exclude
`tests/_review_*/` hides these artifacts from ordinary status; they are retained
on disk, unstaged. The exclusions were not changed.

2. **Findings.**

Every node below is in `tests/_review_rescompr4/test_adversarial.py` and was run
against both named snapshots. Cause lines refer to `cbf77c97`.

**F1 — Must-close: the refusal sanitizer itself escapes when home lookup fails.**

Exact nodes:

```text
test_refusal_when_home_lookup_fails[python]
test_refusal_when_home_lookup_fails[mcp]
```

An ordinary file occupies G6_HOME/research/scratch. G6_HOME remains an absolute,
valid path, but USERPROFILE, HOMEDRIVE, HOMEPATH and HOME are absent for the call.
The test first confirms real `Path.home()` raises; no masker replacement is used.
The original mkdir error is correctly translated, then formatting that refusal
calls `mask_paths`, which calls `Path.home()` unnecessarily for this generic
path-free reason and raises `RuntimeError: Could not determine home directory.`

Python fails at test **91** with that RuntimeError; MCP fails at assertion **44**
(called from **92**) because it returns `G6_E_INVOKE_FAILED`, with no labelled
research result, instead of the storage refusal. **Two failures.**

Cause: `src/g6/research/component.py:214` calls the masker, while **215** catches
only OSError/ValueError; `src/g6/context/redact.py:156` performs the home lookup.
The call from the PathRefused exception handler at `component.py:516` has no
further research-envelope protection. No broad dispatch catch is needed to fix
this local failure.

`40f46a73`: **both nodes pass**. Its refusal formatting does not consult the
masker or need the user's home. This is a repair-3 regression.

**F2 — Must-close: ordinary research refusal reasons and fields echo paths.**

Representative exact nodes:

```text
test_echoed_claim_id_is_private_on_refusal[drive-python]
test_echoed_claim_id_is_private_on_refusal[UNC-mcp]
test_echoed_claim_id_is_private_on_refusal[extended-drive-mcp]
test_echoed_claim_id_is_private_on_refusal[relative-mcp]
test_echoed_claim_id_is_private_on_refusal[home-mcp]
test_echoed_claim_id_is_private_on_refusal[short-name-mcp]
test_nested_ledger_problems_are_private[echa_verify_ledger-mcp]
test_nested_ledger_problems_are_private[echa_evaluate_claims-mcp]
test_nested_ledger_problems_are_private[echa_certificate_view-mcp]
```

The claim-ID matrix supplies a valid synthetic example ledger and asks to evaluate
a missing claim whose ID is a synthetic path. All ten spellings fail through
both doors: drive, UNC, extended drive, extended UNC, forward-slash drive, POSIX,
relative, home-relative, a full 8.3 spelling, and drive-relative. No path is opened
or resolved. The refusal embeds the complete supplied path in the inner and outer
warning_card message/why, outer risks, degradation_reason and block_reason.

A second matrix adds the outer ledger key `C:/rescompr4-private/ledger-field`.
All three ledger-consuming ops correctly return LEDGER_BROKEN, but include the
path in `result.problems[0]` as well as repeated warning/reason fields. This tests
nested output fields, not merely the top warning. The recursive assertion checks
every key and value, including evidence and serialized evidence strings; evidence
does not itself disclose the injected paths in these cases.

The shared privacy assertion fails at test **74**, reached at **118** (claim IDs)
and **132** (ledger problems), with `PATH_DISCLOSURE=[(field, text), ...]`.
**26 failures: 20 claim-ID cases and 6 ledger-field cases.**

Cause: `_scratch_reason` is applied only to PathRefused. Ordinary `_Refused`
reasons/fields are copied without sanitization at
`src/g6/research/component.py:512` (**513** returns them). Raw claim exceptions are
embedded at **309**; raw ledger diagnostics are embedded at **282**, **294–295**
and **333**. For the ledger-key case the diagnostic originates at
`src/g6/core/ledger.py:90`; the adapter is responsible for its public refusal.

`40f46a73`: **all 26 nodes fail identically**. This is inherited and is directly
within the requested check for a path inside an echoed input value; it is not an
attempt to reopen the excluded underlying Python ledger/proposal API findings.

**F3 — Must-close: cancellation before fdopen ownership leaks a descriptor and scratch.**

Exact nodes:

```text
test_fdopen_abort_closes_untransferred_descriptor[python]
test_fdopen_abort_closes_untransferred_descriptor[mcp]
```

The real mkstemp succeeds. Only fdopen is replaced: it raises a custom
BaseException before taking ownership of the descriptor. This exercises the
KeyboardInterrupt ownership path without asking pytest to abort its whole run.
The component closes the descriptor only for OSError. Its finally then tries to
unlink an open Windows file and gets a real WinError 32 sharing violation. Both
doors now return the private storage-refusal envelope, but the descriptor and
scratch file remain. `FDOPEN_ABORT` in the log records the live descriptor,
remaining pathname and returned envelope **before** teardown closes the test
descriptor and removes the file. The test injects no unlink fault or ACL denial.

Both nodes fail at test **254**:
`assert leaked == [], "untransferred fdopen descriptor left open after BaseException"`.
The log also shows the cancellation was replaced by the cleanup refusal.
**Two failures.**

Cause: `src/g6/research/component.py:240–241` protects untransferred ownership
only with `except OSError`; the close is at **245**. Cleanup at **256** runs with
that handle still open. This is an avoidable resource leak, unlike an independent
OS denial of deletion. Closing the untransferred descriptor on cancellation
allows the existing finally to remove its file.

`40f46a73`: **both nodes fail** at the same descriptor assertion. Python exposes
the cleanup PermissionError; MCP returns the generic invoke failure. The leak is
inherited; repair 3 improves its envelope but does not close this ownership gap.

3. **Answers to (a)–(d).**

- **(a) Scratch errors and lifetime:** F1 reproduces a formatter escape; F3
  reproduces untransferred ownership on cancellation. The new stream tests pass
  for enter/close OSError, BaseException mid-write after ownership, and a second
  unlink failure after write/close failure. Mid-write cancellation after stream
  acquisition propagates only after closing the stream and removing scratch.
  Separate open/read PermissionErrors pass through all three ledger ops and
  both doors, with no open reader or leftover scratch. Masker OSError/ValueError
  fallbacks pass. Authentic broken-chain diagnostics remain LEDGER_BROKEN for
  all three ops; they are not mislabeled storage failures. A deliberately denied
  cleanup after malformed JSON supersedes the ledger refusal as the lead ruling
  requires, leaves one recorded file, and reports storage refused; test teardown
  removes it. Ordinary dispatch OSError is still outside the narrow translation.
  Prior-review/shipped probes cover mkstemp, fdopen OSError (including ownership),
  write, read and unlink, including cleanup after an answer was computed.
- **(b) Disclosure and withholding:** the scratch PathRefused matrix passes
  all ten path spellings through both doors. Ordinary research refusals fail F2
  in repeated reasons and nested problems. The recursive checks traverse all
  reply fields. Ordinary path-free text `the device is busy` is retained;
  `retry: the device is busy` and `read/write unavailable` are both replaced by
  the generic fallback because any colon or slash causes withholding. This
  demonstrated over-withholding loses detail but keeps the correct code and
  envelope, so it is a conservative limit, not a further must-close finding.
  An isolated filename with no path syntax is inherently ambiguous and is not
  claimed to be recognized as a path.
- **(c) LF-only splitting:** both ops and both doors pass LF, CRLF, a final CR,
  blank/whitespace lines and no final LF. Each variant first checks the exact
  bytes with the real ECHA reader. Multi-record CR-only input is refused by both
  screen and reader, as required by LF-only JSONL. Review 3's twelve literal
  U+0085/U+2028/U+2029 round trips now pass, as do repair 3's corresponding cases.
  No remaining line-definition disagreement was reproduced.
- **(d) Earlier claims:** all in-scope review 1/2/3 product tests pass. They cover
  eager export without heavy research implementation imports/work, existing-door
  discovery, all seven ops, cost-cap bounds/types, standard screening, repair-code
  routing, per-call opt-in and restoration across contexts/threads/exceptions,
  event screening with its index, and recursive rejection/holding of verified
  output including certificate views. The shipped Python selection and all 54
  repair-3 tests pass. The owner-deferred registry listing is modeled only for
  these tests; no new MCP tool was introduced. MCP probes exercise the actual
  synchronous `invoke_reply` handler behind g6_invoke. Full transport remains
  unestablished under the required no-network guard.

4. **Unreproduced suspicions.**

No additional screen/reader disagreement, ledger-refusal misclassification or
scratch cleanup failure after acquired-stream cancellation was reproduced.
Physical disk-full, persistent filesystem/close failures, arbitrary memory
exhaustion and cancellation during mkstemp itself were not manufactured. The
fault-injected boundary tests establish handling of those injected exceptions,
not every physical OS condition. The F3 interruption is injected at fdopen;
no real interactive Ctrl-C timing experiment is claimed. No finding reopens the
owner-excluded junction-swap race, underlying Python APIs, episode malformed-event
Python behavior, registry listing, or the lane-base one-authority test failure.

5. **Tests stopped by the sandbox / required safety guard.**

`test_real_mcp_transport_storage_conflict` is retained at test **388**. On both
named revisions it stops at **400**, `asyncio.run(call())`, before
`Client(build_server())` starts. Windows asyncio initializes its self-pipe with
socket.socketpair's loopback fallback; `review_tmp.py:31` rejects its connect
under the required no-network guard. No network connection is completed. This
accounts for one failed node in each custom run, separate from product findings.

The unchanged review-3 transport probe is stopped the same way at its own line
294. Logs retain both attempts. The secondary unawaited-coroutine and event-loop
destructor messages result from failed loop initialization. No test was stopped
by temp ACL setup or an unrelated WinError 5. F3's WinError 32 is the actual
component-owned open-handle behavior reproduced by the test, not a sandbox stop.
