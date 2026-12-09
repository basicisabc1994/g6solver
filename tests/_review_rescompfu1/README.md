# Research component follow-up adversarial review 1

1. **Verdict: seven reproduced must-close findings; do not sign off.**

Reviewed `cbf77c975ea85ca33afb9f1aa91ddba3177def44..2ed9b9b29af94db6f02a20ecbdce289a95625097`
on 2026-12-09. Read both commit messages, the diff, review 4's report and
harness, repair tests 1–3 and follow-up repair 1, component.py and mask_paths.

Repair 1 closes every in-scope prior-review product probe, including the
fdopen-before-transfer abort and the unavailable-home sanitizer fallback. Its
120 acceptance cases pass. The new probes below show remaining exits, storage
and allocation gaps, and three new sanitizer/ownership regressions.

All edits, archives, snapshots, homes, logs and test state are confined to this
directory. No commits, network requests, model calls, Codex/Claude program
execution, or agent delegation occurred. **Instruction breach at setup:** before
applying the explicit no-read restriction, I read the installed
`using-superpowers/SKILL.md` and `using-g6/SKILL.md` under the real `~/.codex`.
No further real `~/.codex` or `~/.claude` reads occurred. Those reads were outside
the task's permitted scope; no claim of full procedural compliance is made.

Reproduce from the worktree root:

```powershell
python tests/_review_rescompfu1/run_review.py 2ed9b9b2 -q --tb=short -rP
python tests/_review_rescompfu1/run_review.py cbf77c97 -q --tb=short -rP
python tests/_review_rescompfu1/run_review.py 2ed9b9b2 --prior4 -q --tb=short -k 'not real_mcp_transport'
python tests/_review_rescompfu1/run_review.py 2ed9b9b2 --prior3 -q --tb=short -k 'not real_mcp_transport'
python tests/_review_rescompfu1/run_review.py 2ed9b9b2 --prior2 -q --tb=short
python tests/_review_rescompfu1/run_review.py 2ed9b9b2 --prior1 -q --tb=short -k 'not underlying and not scratch_link_swap'
python tests/_review_rescompfu1/run_review.py 2ed9b9b2 --shipped -q --tb=short -k 'not mcp and not describe_lists'
python tests/_review_rescompfu1/run_review.py 2ed9b9b2 --fu-repair1 -q --tb=short
```

The runner archives tracked production/tests from the **named commit**; it
never imports working-tree production. The safety fixture asserts g6's import
path. Previous reviews are run unchanged as regression evidence, never counted
as new findings. Only fixture/assertion helpers were adapted from review 4.
The same deferred certificate-bound registry listing is modeled as in all
prior reviews and shipped acceptance tests; these runs do not establish that
the unmodified registry exposes research today.

Child programs and socket connections are rejected during tests. NoModel and
disabled host lookup guard provider selection. HOME, USERPROFILE, CODEX_HOME,
CLAUDE_CONFIG_DIR, G6_HOME, TEMP and TMP are redirected here; the home-failure
tests remove their synthetic environment values only for the tested call.
G6_CODEX and G6_CLAUDE name a missing program. Bytecode, pytest caching and
automatic plugin loading are disabled. Ordinary mkdir fixtures avoid pytest's
private-temp ACL operation. No permissions or dependencies were changed.

| Run | Outcome |
| --- | --- |
| New probes, `2ed9b9b2` | 99 must-close failures + 6 conservative-withholding limit failures + 1 dependency stop; 61 passed |
| New probes, `cbf77c97` | 130 failed, 37 passed; differences explained per finding below |
| Unchanged review 4, tip | 116 passed, 1 excluded transport node |
| Unchanged review 3, tip | 508 passed, 1 excluded transport node |
| Unchanged review 2, tip | 99 passed |
| In-scope unchanged review 1, tip | 20 passed, 3 owner-excluded nodes |
| Shipped Python selection and repairs 1–3, tip | 169 passed, 164 deselected, 1 expected deferred-registry xfail |
| Follow-up repair 1, both handlers, tip | 120 passed |

Final custom logs and per-node JUnit outcomes are in
`run-{2ed9b9b2,cbf77c97}/custom-{output.txt,junit.xml}`. The other logs use the
suite names `prior1`, `prior2`, `prior3`, `prior4`, `shipped`, `fu-repair1`.
Ruff passes for all four new Python support/test files. No tracked production
or earlier-review file changed. The pre-existing git exclusion hides this
directory from ordinary status; it was not changed.

2. **Findings.**

Every new node below is in `tests/_review_rescompfu1/test_adversarial.py`.
Cause lines refer to **2ed9b9b2**. Parameter matrices include both `python` and
`mcp` unless stated otherwise; `mcp` calls the real `invoke_reply` handler behind
g6_invoke, not a transport mock. Test failure lines refer to this review's file.

**F1 — Must-close: some refusals never reach the claimed single sanitizer.**

Representative exact nodes:

```text
test_validation_refusal_also_masks_paths[unknown-field-mcp]
test_validation_refusal_also_masks_paths[help-bad-type-python]
test_mcp_exception_detail_also_masks_paths
```

All six validation nodes fail at **36**, reached from **70**. A real unknown
parameter key `C:/fu1-private/secret.json` on the valid echa_example op is echoed
in error, warning_card message/why/risks, degradation_reason and block_reason.
The same occurs for a path-shaped unknown op, and a typed catalogue error on
help. These are real validation paths, with no error-text injection.

The additional MCP exception node fails at **36**, reached from **257**. It
injects a dispatch OSError (deliberately outside scratch I/O), preserves its
correct G6_E_INVOKE_FAILED classification, and finds the raw path in all those
mirrors plus `detail`. This requires sanitizing the failure surface, not
misclassifying a dispatch defect as scratch storage.

Cause: `src/g6/research/component.py:512` skips ops/help and unknown ops in
screen_raw; **518–519** explicitly fall through on extra_forbidden; the sole
outbound pass is only inside `_answer` at **215**. The registry builds the
generic validation text at `src/g6/core/registry.py:274–277`, and hands the
Failure to the outer door. MCP catches component exceptions outside `_answer`
at `src/g6/core/external_data.py:406–408` and builds `detail` at **453–458**.

`cbf77c97`: **all seven nodes fail identically**. Inherited, still within the
explicit every-refusal/every-field claim. Generic validation codes can remain
unchanged while their private path text is masked.

**F2 — Must-close: URL-encoded paths remain recoverable, including nested JSON strings.**

Representative exact nodes:

```text
test_encoded_path_cannot_be_recovered[success-value-drive-mcp]
test_encoded_path_cannot_be_recovered[success-key-UNC-python]
test_encoded_path_cannot_be_recovered[serialized-POSIX-mcp]
test_encoded_path_cannot_be_recovered[refusal-relative-mcp]
```

All **32** nodes fail at **36**, reached from **57**. Standard percent encoding
of drive, UNC, POSIX and relative paths is passed as a certificate value, a
nested mapping key, a serialized JSON string, or a missing claim ID. For example
`C%3A%2Ffu1-private%2Fsecret.json` is returned unchanged. Ordinary URL decoding
recovers the complete original path. No path is opened, and the shared masker
is not replaced.

Cause: `src/g6/research/component.py:181,196–199` masks and searches only the
literal text. Encoded separators/drive syntax are invisible to both the shared
masker and the residual-path check. The fallback is never selected.

`cbf77c97`: **all 32 fail**. Inherited missing coverage; repair's literal-path
tests do not establish containment for the specifically requested encoded form.

**F3 — Must-close: unavailable default/home-relative G6_HOME still raises or becomes invoke-failed.**

Representative exact nodes:

```text
test_missing_default_home_is_storage_refusal[echa_verify_ledger-unset-python]
test_missing_default_home_is_storage_refusal[echa_evaluate_claims-empty-mcp]
test_missing_default_home_is_storage_refusal[echa_certificate_view-home-relative-mcp]
```

All **18** nodes fail. USERPROFILE, HOME, HOMEDRIVE and HOMEPATH are removed and
the test first confirms genuine Path.home() failure. G6_HOME is respectively
unset, empty, or `~/.g6`. This reaches storage for all three ledger-consuming
ops. Python raises `RuntimeError: Could not determine home directory.` at test
**244**; MCP reaches **245** then fails the expected storage-code assertion at
`prior_helpers.py:43`, returning G6_E_INVOKE_FAILED instead. No file is opened.

Cause: `src/g6/research/component.py:249` calls state_path outside any home-error
translation. `src/g6/core/storage.py:41` uses Path.home()/expanduser(); its
state_path wrapper at **52–55** catches OSError/ValueError, not RuntimeError.
The infer handler at `component.py:539–543` also misses that exception. Repair's
sanitizer fallback does not protect the earlier scratch-root lookup.

`cbf77c97`: **all 18 fail**. Inherited. By comparison, all six new tests with
an absolute G6_HOME and unset, failing, or nonexistent synthetic user home pass
on the tip; the two unset-home variants fail at the base, as review 4 reported.

**F4 — Must-close: allocation precedes the ownership try, leaking on cancellation in the gap.**

Representative exact nodes:

```text
test_cancellation_every_allocation_boundary[cleanup-scratch-exit-KeyboardInterrupt-mcp]
test_cancellation_every_allocation_boundary[cleanup-path-construction-SystemExit-python]
test_cancellation_every_allocation_boundary[cleanup-denied-path-construction-GeneratorExit-mcp]
```

All **24** cases for `scratch-exit` and `path-construction` fail at test **193**,
`assert leaked == []`. Real mkstemp creates a real file and descriptor. A local
trace hook raises the chosen real cancellation type when the allocation's
scratch-I/O context returns, or on the next ledger-file line before Path(name).
No unlink denial is needed: the original cancellation propagates, but no close
or unlink runs. CANCELLATION_STATE records both the live descriptor and leftover
file before test teardown closes/removes them. Cleanup-denied variants confirm
the same bypass; that injected denial is never reached for these boundaries.

Cause: `src/g6/research/component.py:250–255` allocates and constructs the Path
before the try starts at **256**. The claimed one try does not own every point
after successful mkstemp.

`cbf77c97`: **all 24 fail with the same leak**. Inherited. This is deterministic
boundary injection, not a claim that an interactive console interrupt was timed.

**F5 — Must-close: cancellation just after fdopen transfer can close another file's reused descriptor.**

Exact decisive nodes:

```text
test_post_fdopen_abort_cannot_close_reused_descriptor[python]
test_post_fdopen_abort_cannot_close_reused_descriptor[mcp]
```

Both fail at test **364**: `assert clobbered == []`. Real fdopen has returned a
real owning stream; a trace hook interrupts the following line before the flag
changes. Cleanup closes its raw descriptor. An independent allocator at the
unlink boundary opens a real decoy file under this test's home and the OS reuses
that descriptor. Closing the still-owning stream (the close its destructor will
eventually perform) now closes the decoy. The log records
`scratch=[11], decoys=[11], clobbered=[11]`. There is no simulated fstat result.

The **12** `post-fdopen` matrix nodes also fail at **194**, observing the owning
stream still open after the raw descriptor was closed; cancellation itself is
preserved, with and without an independent unlink denial.

Cause: `src/g6/research/component.py:258–259` records transfer on the *next*
line after fdopen has transferred ownership. **269–271** therefore raw-close a
descriptor already owned by `stream`; that stream never entered its with block.

`cbf77c97`: **both decisive reused-descriptor nodes pass**, recording distinct
scratch/decoy descriptors `[11]`/`[12]`. The old code does leak the stream at
this interruption point (so the 12 boundary matrix nodes fail there too), but
does not raw-close it before reuse. The decoy corruption is a repair regression.

**F6 — Must-close: masked mapping keys silently overwrite evidence.**

Exact nodes:

```text
test_private_mapping_keys_do_not_silently_delete_evidence[python]
test_private_mapping_keys_do_not_silently_delete_evidence[mcp]
```

Both fail at test **81**, `assert len(detail) == 2`. A successful certificate
view contains two independent nested evidence entries keyed by distinct private
paths. The result has just one entry:
`{'[withheld: possible private path]': {'outcome': 'second evidence'}}`.
The first path-free evidence value vanished, with an ok/qualified-draft result
and no indication of dropped entries. Withholding path text is expected;
silently selecting one of multiple evidence values is not faithful masking.

Cause: `src/g6/research/component.py:201` rebuilds the mapping with sanitized
keys without detecting collisions. Multiple paths all become the same key.

`cbf77c97`: **both nodes pass** the retention property. These nodes intentionally
do not assert privacy too; base privacy failures are covered separately by F2
and review 4. Silent entry deletion is a repair regression.

**F7 — Must-close: the new unbounded recursive sanitizer defeats the door's depth bound.**

Exact nodes:

```text
test_deep_success_value_keeps_door_depth_bound[2000-python]
test_deep_success_value_keeps_door_depth_bound[2000-mcp]
```

Both fail on ordinary nested certificate data with no paths or injected
exceptions. Python fails at test **296** with RecursionError inside `_outbound`;
MCP fails at test **298**, returning G6_E_INVOKE_FAILED. The same test's eight
100/240/400/600-depth controls retain bounded replies on the tip.

Cause: `src/g6/research/component.py:201–205` recursively traverses containers
without a depth/visit bound, before the ordinary door's depth-limited copy at
`src/g6/core/door.py:166` can operate. The exception occurs in traversal, outside
the local catch around mask_paths.

`cbf77c97`: **both nodes pass**, as do all eight controls. Python returns the
draft with its bounded copied detail; MCP returns its bounded blocked answer
with G6_E_BLOCKED, rather than a failed invocation. This is a repair regression.

**L1 — Limit: legitimate slash-bearing prose is withheld wholesale.**

`test_benign_nonpath_content_is_retained[pass/fail-mcp]` is representative of six
failures at test **90** (pass/fail, sensitivity/specificity, input/output, both
doors). The original text becomes `[withheld: possible private path]`. Cause:
`src/g6/research/component.py:181,199`. **All six pass on cbf77c97.** This loses
legitimate detail, but is the conservative relative-path policy already noted
as a limit by review 4. It is not an additional must-close demand.

3. **Answers to (a)–(d).**

- **(a) Sanitizer:** the ten new raw device/extended/mixed-case/8.3/escaped-JSON
  success cases pass; review 4's complete raw-path/refusal/nested-problems matrix
  and all 120 follow-up acceptance cases pass. F1 proves bypasses on validation
  and exception exits, F2 proves reversible percent-encoded disclosure in both
  success and refusal fields, F6 proves key-collision loss, and F7 proves an
  output-traversal regression. L1 records over-withholding. There was no observed
  reconstruction of already withheld literal text; encoded text survives the
  pass rather than being masked and then reversed.
- **(b) Home independence:** the sanitizer does tolerate the tested unavailable
  home with an absolute G6_HOME, including a PermissionError lookup fault and a
  nonexistent synthetic home root. This does not establish independence of
  scratch setup: F3 fails when storage itself needs the home lookup. No attempt
  was made to write to an actual odd drive root or the real user home.
- **(c) Ownership and cleanup:** all 36 matrix cases injecting before fdopen
  takes ownership, mid-write, or at reader audit preserve the original
  KeyboardInterrupt/SystemExit/GeneratorExit, close what they own, and remove
  scratch unless unlink is independently denied. Denied unlink leaves the
  recorded file and preserves cancellation; teardown removes it. The 24 gap
  cases fail F4 and the 12 post-transfer cases fail F5. The reused-descriptor
  test demonstrates an actual second close, not only a possible stale stream.
  Earlier review tests cover ordinary fdopen/write/read/unlink errors, stream
  close errors, real read-only cleanup, and refusal-vs-cleanup precedence.
- **(d) Regressions/MCP pins:** all in-scope prior-review probes pass; the shipped
  Python selection and repairs pass; all seven real op inputs pass through the
  MCP handler. Source-level MCP tool registrations and the original pin are
  unchanged in this range. Dynamic server/tool-schema pin verification remains
  unestablished because of the incompatible installed FastMCP (below). These
  results do not claim transport coverage or remove the deferred-registry limit.

4. **Unreproduced suspicions.**

No further literal-path disclosure or transformation that recovers a withheld
literal was reproduced. Bare filenames without path syntax remain ambiguous.
Arbitrary encodings beyond the tested percent forms, physical disk-full,
persistent kernel close refusal and interruption *inside* mkstemp before it
returns are not established. The cancellation experiments inject exact boundary
exceptions; no physically timed Ctrl-C experiment is claimed. Cyclic Python-only
containers and broad output-size exhaustion were not separately probed. No
finding reopens the owner's excluded underlying-ledger/proposal APIs,
junction-swap race, base one-authority failure, or known loopback transport stop.

5. **Tests stopped by sandbox/environment.**

No new test was stopped by WinError 5, temp ACL setup or socketpair. The named
known transport probes were deliberately excluded, retained unchanged in their
original suites, and not reported as findings. Ordinary temp fixtures succeeded.
Git status later warned that two empty tempfile-created test-home directories
from shipped conftest could not be enumerated; this stopped no test and no ACL
was changed.

`test_mcp_tool_names_and_invoke_schema_pins` is retained and fails on **both**
revisions at test **272**, before it can compare registered names/schemas.
`src/g6/mcp/families.py:108` calls absent FastMCP.get_tools during build_server.
The captured version is **FastMCP 3.4.2**; `pyproject.toml:39` requires
**fastmcp>=2.14,<3**. This is a dependency/environment stop, **not a product
finding** or a sandbox denial. No package install, network access, production
shim or dependency mutation was attempted. The test can establish the actual
pin once rerun with the project's declared dependency version.
