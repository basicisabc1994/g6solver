# Research component follow-up adversarial review 3

1. **Verdict: do not sign off.**

Reviewed `b8f8e3825641d29057e230a3a77dcae1ccb33f4d..284a7346f1f0e1d6036dbcf0ccddfefb27539f59`
on 2026-12-09. There are two reproduced cancellation defects in the new close
helper: a new open-stream/scratch leak and an unresolved double exit. A third
reproduced issue conflicts with the literal claim that the original ordinary
exception propagates; it is inherited cleanup-precedence behavior, explicitly
distinguished below from a repair 3 regression.

Read both commit messages and the full diff, follow-up review 2's report and
tests, the repair 3 tests, component.py, and core/storage.py. The requested
`src/g6/research/storage.py` does not exist; research imports core/storage.py.

Every finding below has a new failing test here, run against archived production
at both named revisions. No production, prior test, or tracked file was changed.
No commits, network requests, model calls, Codex/Claude launches, or delegation
occurred. All generated state and new files are in this directory.

**Setup scope breach:** before enforcing the worktree-only restriction, I read
one installed `superpowers/using-superpowers/SKILL.md` under the real `~/.codex`.
That read violated the task's explicit restriction. There were no further reads
there or to real user configuration. This report does not claim full procedural
compliance.

Reproduce from the worktree root:

```powershell
python tests/_review_rescompfu3/run_review.py 284a7346 -q --tb=short -rs
python tests/_review_rescompfu3/run_review.py b8f8e382 -q --tb=short -rs
```

The runner uses review 2's named-commit archive/import method. Production is
loaded from `snapshot-REV/src`, and the new tests assert that import location.
The two snapshots, archives, synthetic homes, temp files and logs stay here.
HOME, USERPROFILE, CODEX_HOME, CLAUDE_CONFIG_DIR, G6_HOME, TEMP and TMP are redirected
here. Both host programs point to a missing path, host discovery is disabled,
and G6_DISABLE_LLM is set. Tests reject subprocess creation and socket connects.
Automatic pytest plugins, bytecode writes, pytest caching and FastMCP update
checks are disabled. Ordinary mkdir fixtures avoid pytest's private-temp ACL
operation; no ACL, dependency or repository ignore rule was changed.

As in earlier reviews, `listed` isolates the deferred research registry/catalogue
listing. It makes the existing Python door and synchronous `invoke_reply` handler
behind `g6_invoke` testable; this is not evidence of issuance or real MCP transport.
Home probes substitute NoModel to isolate research from the held pre-dispatch
provider/home lookup. Other probes use the normal handler with fake storage.

| Final run | Outcome |
| --- | --- |
| New tests, 284a7346 | 28 finding failures, 1 known dependency stop, 371 passed, 2 inapplicable skips |
| New tests, b8f8e382 | 63 failed, 337 passed, 2 inapplicable skips |
| Prior review 1 selection | 20 passed, 3 owner exclusions |
| Prior review 2 | 99 passed |
| Prior review 3 selection | 508 passed, 1 owner transport exclusion |
| Prior review 4 selection | 116 passed, 1 owner transport exclusion |
| Follow-up review 1 selection | 135 passed, 6 strict xfails, 26 deselected |
| Follow-up review 2 selection | 384 passed, 1 known dependency pin excluded |
| Follow-up repair 1 | 120 passed |
| Follow-up repair 2 | 129 passed, 12 strict issuance xfails |
| Follow-up repair 3 | 176 passed |

Logs and JUnit files are in `run-284a7346/` and `run-b8f8e382/`.
The final new-suite logs are `custom-output.txt` and `custom-junit.xml`.
Ruff passes on the three new Python files with `--no-cache`.

2. **Findings.**

Test line numbers refer to `test_adversarial.py` in this directory. Production
cause lines refer to **284a7346**. The cancellation probes wrap real fdopen
streams and use deterministic line tracing; they do not claim a physically timed
Ctrl-C experiment. Each matrix covers KeyboardInterrupt, SystemExit,
GeneratorExit and asyncio.CancelledError through both Python and MCP handlers.
Injected leaks are measured, then explicitly closed and removed before asserting.

**F1 — Must-close: cancellation before the helper's exit call leaks the owning stream and scratch file.**

Representative exact nodes:

```text
test_close_helper_cancellation_boundaries[before-exit-KeyboardInterrupt-python]
test_close_helper_cancellation_boundaries[before-exit-CancelledError-mcp]
```

All **eight** before-exit nodes fail at **135**:

```text
AssertionError: owning stream left open: exits=0, closed=[False]
CLOSE_BOUNDARY {'boundary': 'before-exit', 'exits': 0, 'closed': [False],
                'leftovers': 1, 'original_preserved': True}
```

Cause: `src/g6/research/component.py:342` is inside a try whose unconditional
finally at **344** marks `stream_exited = True`. An interruption at the call
line, before `owned_stream.__exit__` runs, still executes that finally. The
outer cleanup calls the helper at **370**, but the flag now makes it do nothing.
The file-object ownership flag also correctly prevents a raw descriptor close,
so nothing closes this stream. Windows then refuses to unlink the open scratch
file; the cancellation-preservation handler suppresses that cleanup refusal.
The original cancellation survives, but so do the descriptor and scratch file
until the test releases them. This is after successful mkstemp/fdopen ownership
assignment, not the acknowledged pre-assignment gap inside mkstemp.

**b8f8e382: all eight pass.** The same probe interrupts its direct exit-call
line instead; its outer cleanup closes the stream once and removes the file.
This is a repair 3 regression.

**F2 — Must-close: cancellation after successful exit still executes the stream exit twice.**

Representative exact nodes:

```text
test_close_helper_cancellation_boundaries[after-exit-KeyboardInterrupt-mcp]
test_close_helper_cancellation_boundaries[after-exit-GeneratorExit-python]
```

All **eight** after-exit nodes fail at **136**:

```text
AssertionError: stream exit count=2; expected exactly one
CLOSE_BOUNDARY {'boundary': 'after-exit', 'exits': 2, 'closed': [True],
                'leftovers': 0, 'original_preserved': True}
```

Cause: `src/g6/research/component.py:342` returns from the real stream exit
before **344** records that fact. Cancellation at **344**, before the assignment,
leaves the flag false, and outer cleanup at **370** repeats the exit. Moving the
flag into a helper moved the old interruption window rather than removing it.
The shipped repair 3 test traces `_ledger_file`'s code only; it does not trace
this nested helper's code, which is why its post-close matrix passes.

**b8f8e382: all eight fail.** The old `stream_closed = True` boundary has the
same result. This is the unresolved earlier double-exit issue, not a new
regression. The real stream is closed, the scratch file is removed, and the
original cancellation propagates. No reused-descriptor corruption is claimed.

**F3 — Must-close against literal claim 4: an independent cleanup fault replaces an ordinary original exception.**

Representative exact nodes:

```text
test_original_exception_survives_cleanup[exit-oserror-write-python]
test_original_exception_survives_cleanup[unlink-oserror-reader-mcp]
```

There are **12** failures: close cleanup after an enter/write defect, and unlink
cleanup after an enter/write/close/reader defect, on both handlers. Every node
asserts that its original RuntimeError was actually raised. Without the cleanup
fault, the corresponding controls preserve the Python exception and MCP's
G6_E_INVOKE_FAILED outcome.

Python fails at **209**, `assert escaped is original`: no exception escapes and
the answer has G6_E_RESEARCH_INPUT_INVALID. MCP fails at **211**:

```text
assert 'G6_E_RESEARCH_INPUT_INVALID' == 'G6_E_INVOKE_FAILED'
```

Cause: `src/g6/research/component.py:363` records only whether the original
exception is a cancellation. Cleanup's OSError is converted to PathRefused,
and **386–387** re-raise it whenever the original was an ordinary Exception.
The component's **645–647** then returns a scratch-storage refusal instead of
propagating the original RuntimeError. This establishes exception/code
replacement, not path disclosure.

**b8f8e382: the same 12 fail**, plus two close-cleanup nodes fixed by the new
helper. This behavior is inherited. The code explicitly says cleanup refusal
supersedes an ordinary answer/error, and prior review 4's
`test_cleanup_refusal_supersedes_real_ledger_refusal` intentionally retains
storage-refusal precedence over a ledger refusal. Thus this finding is a
conflict with the latest supplied claim, not a claim that historical cleanup
precedence was accidental. It needs closure against that claim; if the lead
retains the older policy, it should be recorded as a limit with that narrower
exception-preservation promise. No such waiver is assumed here.

3. **Answers to (a)–(e).**

- **(a) Detection-only decoding:** 294 new mixed-depth cases pass, covering UNC,
  extended, device, NT, 8.3, relative and drive-relative forms, zero/one/two/six/
  seven/eight/nine encoding rounds, mapping keys, values and JSON nested in JSON.
  The whole path-bearing field is withheld. Six key/value split controls pass.
  Eight benign decoding-cap controls preserve the original string. Previous
  follow-up 2's 384 passing nodes add its benign percent/invalid-byte literals,
  mixed escapes, larger caps, key collisions and deeper nesting. No reproduced
  decoded-path disclosure or benign percent rewrite remains on the tip. The
  split controls each contain a path-bearing fragment; arbitrary reconstruction
  from independently path-free fragments is not established by these tests.
- **(b) One home object/containment:** all six new ledger-op/door nodes observe
  exactly one research home lookup, the same object by identity passed to
  contained, allocation only under its scratch folder, and no home text in the
  answer. Twelve non-ledger op/door controls make no research home lookup.
  Five lexical escape controls (`..`, mixed separators and drive-relative
  names) and two native local-junction-out-of-home controls pass. No scratch
  allocation occurs through that junction. Existing home-guard regressions also
  pass. The held pre-dispatch door lookup is not reopened.
- **(c) Guard exceptions and storage refusals:** all shipped repair 3 home
  Exception/cancellation matrices pass. Four additional real contained-path
  resolution fault nodes (OSError/ValueError, both handlers) retain the stable
  storage refusal and mask the injected path. Prior allocation/read/storage
  faults pass. BaseException cancellations remain distinguishable from ordinary
  Exceptions and propagate. This does not promise that arbitrary implementation
  defects after the guard are converted into storage refusals. F3 identifies
  the separately reproduced loss of the original ordinary defect on cleanup.
- **(d) Cleanup:** F1 and F2 refute the unconditional once-only claim. The
  ordinary stream enter/write/exit cancellation plus independent cleanup-failure
  controls all pass (24 nodes), and original cancellation identity is preserved
  even in both failing helper-boundary matrices. Prior allocation-boundary,
  descriptor transfer and reuse probes pass. No new raw double-close or
  descriptor-reuse damage was reproduced. F3 records ordinary-exception masking.
- **(e) Regressions/MCP pins:** the selected earlier reviews and all follow-up
  repair suites pass as tabulated: 1,687 passes and 18 retained strict xfails.
  Earlier tests are regression evidence only. The reviewed diff changes no MCP
  registration or signature; prior review 2 covers all seven operations through
  the Python and g6_invoke handler doors. Dynamic tool-name/schema pin success
  cannot be claimed in the installed FastMCP environment; see item 5.

The regression runs used the following flags on this directory's runner, which
keeps their generated output here rather than modifying prior review directories:

```powershell
python tests/_review_rescompfu3/run_review.py 284a7346 --prior1 -q --tb=short -k 'not underlying_ledger_handles_malformed_standard and not underlying_proposal_rejects_oversized_cost and not scratch_link_swap_does_not_write_outside_home'
python tests/_review_rescompfu3/run_review.py 284a7346 --prior2 -q --tb=short
python tests/_review_rescompfu3/run_review.py 284a7346 --prior3 -q --tb=short -k 'not real_mcp_transport_storage_conflict'
python tests/_review_rescompfu3/run_review.py 284a7346 --prior4 -q --tb=short -k 'not real_mcp_transport_storage_conflict'
python tests/_review_rescompfu3/run_review.py 284a7346 --priorfu1 -q --tb=short -k 'not benign_nonpath_content_is_retained and not mcp_exception_detail_also_masks_paths and not mcp_tool_names_and_invoke_schema_pins and not missing_default_home_is_storage_refusal'
python tests/_review_rescompfu3/run_review.py 284a7346 --priorfu2 -q --tb=short -k 'not g6_invoke_registration_pins'
python tests/_review_rescompfu3/run_review.py 284a7346 --fu-repair1 -q --tb=short
python tests/_review_rescompfu3/run_review.py 284a7346 --fu-repair2 -q --tb=short
python tests/_review_rescompfu3/run_review.py 284a7346 --fu-repair3 -q --tb=short
```

4. **Unreproduced suspicions.**

No additional finding is made for cross-field reconstruction of independently
path-free fragments, encodings outside the tested percent/JSON forms, hostile
Python path objects, native persistent close failures, or physically timed
interrupts. A network/device G6_HOME was not exercised because the task forbids
network effects. No new path disclosure, containment escape, sanitizer lookup,
key-collision loss or descriptor-reuse damage was reproduced on the tip.
The held/excluded items in the task were not promoted to findings.

5. **Tests stopped by sandbox/environment.**

No new test was stopped by WinError 5, pytest temp ACLs, socketpair or junction
setup. The open-file unlink refusal in F1 is an observed consequence of the
leaked stream, not a sandbox setup stop. Both native junction probes pass.

`test_g6_invoke_registration_pins` is retained and fails at **434** on both
revisions before either pin assertion: `src/g6/mcp/families.py:108` calls
`FastMCP.get_tools`, which is absent in installed FastMCP **3.4.2**. The project
requires `fastmcp>=2.14,<3`. This is the known dependency stop, not a new finding;
no compatibility shim, dependency installation or real transport claim is made.

Two `exit-oserror/reader` exception-precedence nodes explicitly skip because
the injected close fault prevents the reader defect from ever being reached.
These are inapplicable combinations, not sandbox stops.

During harness development an initial reader probe used a record refused before
the reader, a non-ledger probe incorrectly required a fixture's domain result
to be successful, and a junction helper import collided with an installed tests
namespace. Those harness mistakes were corrected before the final runs; none
is counted as a finding or environment denial.
