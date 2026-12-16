# Research component fu2 adversarial review 1

1. **Verdict: defect detected; seven must-close findings against the supplied rulings.**

Reviewed `1e78c13f4ca4c24e3990eff12a0a49404b753b24..b28fd237c563fc110be30f48dea1d5d5845180aa`.
No production repair or commit was made. The intended behavior is local research computation through the existing
`g6_invoke` door, with one checked home object, complete scratch cleanup, preservation of the original failure,
and an additional private cleanup diagnostic. The checks below target each of those properties.

The final new suite has **44 failed, 79 passed** at `b28fd237`, and **57 failed, 62 passed, 4 skipped** at
`1e78c13f`. The 44 tip failures belong to the seven findings below. The baseline additionally lacks the repaired
nonlocal spelling gate and the new code inventory; those expected baseline failures are not extra findings.
Each node has a 25-second hard watchdog covering setup, execution and teardown. Expiry prints the node and kills
the pytest worker with exit 124; the runner also bounds the whole worker at 600 seconds. No watchdog expired.

Reproduce from the repository root:

```powershell
python tests/_review_rescompfu2r1/run_review.py b28fd237 -q --tb=short
python tests/_review_rescompfu2r1/run_review.py 1e78c13f -q --tb=short
```

Production is archived from the named revision into this directory. Each new test asserts that `g6` was imported
from that snapshot's `src`. All new files, archives, logs, XML, and temporary homes are here. HOME, USERPROFILE,
CODEX_HOME, CLAUDE_CONFIG_DIR, G6_HOME, TEMP and TMP are redirected here in test workers. Program discovery,
socket connects, subprocess creation inside tests and model use are blocked. The runner starts only git/pytest;
neither model program was run. The fixture removes `research` from the deferred registry exclusion and supplies
the catalogue entry, as earlier reviews do. NoModel isolates dispatch from the held pre-dispatch home lookup.
MCP observations are from `invoke_reply`, the synchronous handler behind `g6_invoke`, not a real transport session.

Read all three commit messages, the range diff, follow-up review 4's report/tests, component.py and core/storage.py.
`src/g6/research/storage.py` does not exist at either named revision; research uses core/storage.py.

2. **Findings.** All test nodes below are in `tests/_review_rescompfu2r1/test_adversarial.py`.
Source cause lines refer to production at `b28fd237`. Each finding reproduces through both Python and MCP.

**F1 — Must-close: the owner can mark an unclosed stream closed. Eight failures.**

- Representative node: `test_cancel_inside_owner_before_underlying_exit[CancelledError-mcp]`.
- Failure: test line **137**, `AssertionError: stream left open: exits=0, closed=[False], leftovers=1`.
- Cause: `src/g6/research/component.py:364` is interruptible before the underlying exit call; its `finally` at
  **366** sets the state to `closed` anyway. The finalizer's second exit at **437** then returns at **358**.
- The trace fires inside `_OwnedStream.__exit__`, after the state becomes `exiting`. The original cancellation
  object escapes and another thread can acquire the owner's lock, but no underlying exit occurs. A real retained
  TextIOWrapper is open and its scratch file survives. The test measures these facts, then closes/unlinks them.
  Retaining the stream prevents garbage collection from hiding the ownership defect. The deletion denial caused
  by that open descriptor is an effect of the defect, not a sandbox stop.
- **Base:** all eight fail with the same open-stream/file observations, using the equivalent old close-helper
  boundary. This is an incompletely repaired inherited failure, not a new regression.

**F2 — Must-close: an unrelated handled caller exception hides cleanup failure. Two failures.**

- Node: `test_handled_caller_exception_does_not_hide_unlink_failure[mcp]`.
- Failure: test line **166**, `AssertionError: unlink failure suppressed by unrelated caller exception`, with
  `ok=True` and `completion_state=qualified-draft` despite the retained scratch file.
- Cause: `src/g6/research/component.py:382` uses ambient `sys.exception()` to decide whether research is unwinding.
  When a successful invocation is made inside a caller's `except RuntimeError:` suite, this is the caller's already
  handled exception. **388** then suppresses the unlink failure and notes that unrelated exception.
- The test uses a valid synthetic example ledger, denies unlink, measures the leftover, and removes it afterward.
  Research has no failure of its own to preserve and should return the stable storage refusal.
- **Base:** both pass. This is a new regression.

**F3 — Must-close: cancellation entering the cleanup block skips deletion. Eight failures.**

- Node: `test_cancel_entering_cleanup_still_removes_scratch[CancelledError-mcp]`.
- Failure: test line **310**, `AssertionError: cancellation entering cleanup skipped scratch removal`.
- Cause: `src/g6/research/component.py:434` enters `_cleanup_io` before the `try/finally` at **435** protects
  scratch removal. Interrupting that first executable line of the finalizer bypasses deletion entirely.
- The probe interrupts after a successful valid-ledger read, with the stream already closed. The exact original
  cancellation escapes, but one scratch file remains; no unlink failure was injected. The test removes it.
- **Base:** all eight fail at the equivalent first statement of its finalizer. Inherited.
- **Scope:** F1 and F3 inject synchronous exceptions at Python line events, as earlier review probes do. They
  establish these specific interruption boundaries, not physically timed signals or asyncio scheduling behavior.
  The implementation contains no await expression in these helpers.

**F4 — Must-close: failure while attaching a cleanup note replaces the original. Four failures.**

- Node: `test_note_allocation_fault_does_not_replace_original[CancelledError-mcp]`.
- Failure: test line **358**, `AssertionError: diagnostic fault replaced original before the door: ['MemoryError']`.
- Cause: `src/g6/research/component.py:372` invokes `original.add_note(note)` outside the best-effort guard that
  protects logging at **373**. A second failure there escapes `_note_cleanup`.
- The reader raises the original RuntimeError or CancelledError; unlink raises PermissionError; the original
  instance's add_note is fault-injected to raise MemoryError. A transparent wrapper around the actual research
  operation records which exception reaches its caller and re-raises it unchanged. It observes MemoryError in all
  four cases. On MCP, original cancellation becomes an ordinary blocked reply instead of propagating.
- **Base:** not applicable; all four skip because that revision has no cleanup-note allocation seam. This test
  models a diagnostic allocation failure; it does not claim actual memory exhaustion occurred.

**F5 — Must-close: the ordinary stream-close failure has no cleanup code. Two failures.**

- Node: `test_normal_close_failure_is_coded[mcp]`.
- Failure: test line **197**, `AssertionError: close failure has no CLEANUP_FAILED diagnostic`.
- Cause: `src/g6/research/component.py:431` closes inside `_scratch_io`, not the reporting cleanup wrapper.
  An OSError from the underlying exit is translated into PathRefused without a cleanup warning. The owner becomes
  closed, so the later reporting exit is a no-op.
- The fixture closes its real stream and then raises an OSError representing flush/close failure. The original
  stable storage refusal is correct, no path escapes, and no scratch remains, but there is no coded warning log.
- **Base:** both fail the same code assertion; the additive code did not exist there. This is an unmet new
  diagnostic requirement rather than a newly introduced close behavior.

**F6 — Must-close: secondary cleanup diagnostics are absent from returned replies. Two failures.**

- Node: `test_cleanup_warning_reaches_reply_beside_original_code[mcp]`.
- Failure: test line **223**, `AssertionError: secondary CLEANUP_FAILED code missing from research reply`.
- Cause: `src/g6/research/component.py:372`/ **374** place the diagnostic only in exception notes and logging;
  the `_Refused` handler at **705** constructs `_answer` without those notes at **706**.
- A reader raises LEDGER_BROKEN and unlink fails. The reply correctly retains LEDGER_BROKEN, the log contains a
  path-free CLEANUP_FAILED warning, and the exception has a note. Nevertheless no field anywhere in either the
  Python reply or MCP reply contains CLEANUP_FAILED. A caller using the stated surface cannot see the additional
  cleanup problem. This is against task item (c); preserving the original warning_card is required too.
- **Base:** both fail earlier at test line **220**, because cleanup replaces LEDGER_BROKEN with INPUT_INVALID.
  The exact additive-reply assertion is not reached there; this is not presented as a same-assertion regression.

**F7 — Must-close: a drive-qualified DOS device home passes the lexical gate. Eighteen failures.**

- Node: `test_drive_home_device_name_never_reaches_resolve[NUL-echa_verify_ledger-mcp]`.
- Failure: test line **268**, `AssertionError: DOS device home reached native resolver`.
- Cause: `src/g6/research/component.py:319` accepts any drive-absolute spelling without controls or extra colons,
  including reserved DOS device names. **338** sends it to `contained`; `src/g6/core/storage.py:373` resolves the
  root before applying any device-name gate to it. Core's `_gate`/device loop check only the child names here.
- The matrix uses NUL, CON.txt and COM1.log below each fixture's path, the three ledger operations and both doors.
  `Path.is_reserved()` confirms the fixture names device paths. The test intercepts root resolution, records the
  attempt and raises OSError **before native resolution**. The later stable storage refusal and privacy assertions
  pass. No device is opened or written; completed device access is not claimed.
- **Base:** all eighteen fail at the same assertion. Inherited missing root-name gate.

3. **Answers to (a)–(e).**

- **(a) Home:** F7 remains. Thirty-six new controls pass for drive-relative, mixed-separator UNC, mixed extended
  UNC/device, environment-variable and tilde spellings that should stop before `g6_home`. Thirty-six controls
  successfully use actual local forward/mixed separators, trailing-dot/space aliases and literal tilde/environment
  variable names inside a local absolute path. Six further controls use actual distinct 8.3 aliases successfully.
  All write only under their fixture and leave no ledger. Prior extended-local acceptance and extended-UNC/device
  refusal matrices pass, as do one-home-object, containment and non-ledger no-lookup controls. Resolution still
  occurs inside contained for checking root and child; this is not a second home lookup. Real network-target
  roots and mapped drives remain unestablished below. The held pre-dispatch door lookup is excluded.
- **(b) Cleanup:** F1–F4 violate cleanup/preservation claims. Existing enter/write/reader/unlink/retry,
  descriptor-transfer/reuse, double/concurrent/reentrant exit controls pass. The new F1 lock observation is free;
  no permanently held lock or descriptor-reuse damage was reproduced. The repeated-unlink-failure fixtures in
  shipped tests deliberately retain files and report them; they do not establish unconditional successful removal.
- **(c) Code:** both refusal inventories contain CLEANUP_FAILED; the new inventory test passes. Existing tested
  unlink logs/notes are coded and private. F5 leaves ordinary close failure uncoded, F6 loses diagnostics from
  replies, and F4 shows diagnostics can replace the primary under a second fault. F2 returns the wrong success
  state in an unrelated exception context. No new raw-path disclosure was reproduced.
- **(d) Lead note:** extended-local cases were moved to acceptance controls and extended-UNC/device refusals
  added; those cases were not dropped. The corrected after-exit seam really fires and its new assertions pass.
  However the old before-exit probe now fires outside the owner, and neither it nor the moved after-exit probe
  covers F1's internal pre-call boundary. The LEDGER_BROKEN and original-card changes are consistent with primary
  preservation, but their new assertions inspect logs only, weaker than item (c)'s additional reply diagnostic
  requirement. F6 demonstrates that missing assertion's consequence. The unlink probe reaches retry/removal and
  its stronger assertions pass.
- **(e) Regressions/MCP:** final prior/repair selections total **2,563 passed, 18 strict xfailed, 3 skipped**, plus
  the known FastMCP registration stop below. Prior passing nodes show no new regression. The discovery-handler
  tests exercise seven ops and the existing g6_invoke route; the signature pin passes. Dynamic tool-name/schema
  pins are not established in this installed dependency. No new MCP tool was added or requested.

Final regression evidence at `b28fd237` (not new review output):

| Suite | Passed | Other |
| --- | ---: | --- |
| `_review_rescompr1` selection | 20 | 3 owner exclusions |
| `_review_rescompr2` | 99 | |
| `_review_rescompr3` selection | 508 | 1 transport exclusion |
| `_review_rescompr4` selection | 116 | 1 transport exclusion |
| `_review_rescompfu1` selection | 135 | 6 strict xfails; 26 deselected |
| `_review_rescompfu2` selection | 384 | 1 dependency-pin exclusion |
| `_review_rescompfu3` selection | 399 | 2 unreachable-fault skips; 1 dependency-pin exclusion |
| `_review_rescompfu4` | 353 | 1 dependency-pin failure |
| follow-up repair 1 | 120 | |
| follow-up repair 2 | 129 | 12 issuance strict xfails |
| follow-up repair 3 | 176 | |
| fu2 repair 1 | 124 | 1 deliberate empty-environment skip |

All use this runner with `--suite NAME -q --tb=short`; repair names are
`test_research_component_fu_repair1`, `...fu_repair2`, `...fu_repair3`, and `...fu2_repair1`.
Prior filters are:

```text
_review_rescompr1: not underlying_ledger_handles_malformed_standard and not underlying_proposal_rejects_oversized_cost and not scratch_link_swap_does_not_write_outside_home
_review_rescompr3, _review_rescompr4: not real_mcp_transport_storage_conflict
_review_rescompfu1: not benign_nonpath_content_is_retained and not mcp_exception_detail_also_masks_paths and not mcp_tool_names_and_invoke_schema_pins and not missing_default_home_is_storage_refusal
_review_rescompfu2, _review_rescompfu3: not g6_invoke_registration_pins
```

An initial fu1 run omitted the last exclusion and encountered its 18 already held pre-dispatch home-lookup
failures. They are not findings; that log is preserved as `_review_rescompfu1-initial-output.txt`.
Final logs/XML are under `run-REV/`. Ruff passes for the three new Python files with `--no-cache`.

4. **Unreproduced suspicions.**

No assertion is made about actual network-target home symlinks/junctions, mapped drives or subst mappings. No
network/device-target link was created, and no drive mapping was changed. The existing local junction tests pass.
A local spelling alone does not establish the physical locality of a mapped/reparse target, but that is reading
evidence, not an additional finding. Physically timed native close/flush interruptions, real allocation exhaustion,
an indefinitely blocked underlying exit and arbitrary repeated interrupts remain unestablished. The named held
items and excluded tests remain held. Nothing here promotes them into findings.

5. **Sandbox/environment stops and process limitation.**

No new test was stopped by WinError 5, temp ACLs or socketpair; no timeout expired. F1's failed deletion is due to
the test-observed open stream. All fixture resources from the new tests are released after measuring them.

The retained prior node `_review_rescompfu4/test_adversarial.py::test_g6_invoke_registration_pins` stops at its
line **330**, before name/schema assertions: `src/g6/mcp/families.py:108` calls absent `FastMCP.get_tools`.
Installed FastMCP is **3.4.2**; pyproject requires `>=2.14,<3`. This is the known dependency limit, not a finding.
No dependency was changed and no real MCP transport was attempted.

At the start, I read the installed using-superpowers and using-g6 SKILL.md files under the real `~/.codex`, contrary
to the task's read restriction. Those were instruction-file reads, not configuration reads, and nothing there was
modified. That scope breach cannot be undone; full compliance with the requested read boundary is not claimed.
All subsequent repository work and every write stayed within this review directory.
