# Research component adversarial review 2

Verdict: **defect detected; repair 1's F2 envelope claim remains incomplete**.
Two must-close causes reproduce at `e7cf7e96`; both also reproduce at `8eed8ed2`.
These are remaining defects, not regressions introduced by repair 1. No production
files were edited and no commits, network requests or model calls were made.

## Reproduce

From the worktree root:

```powershell
python tests/_review_rescompr2/run_review.py e7cf7e96 -q --tb=short
python tests/_review_rescompr2/run_review.py 8eed8ed2 -q --tb=short
```

The runner resolves the revision to a full commit, archives `src tests
pyproject.toml` under this directory, and runs pytest from that snapshot with its
`src` and root first on `PYTHONPATH`. Tests assert the production import location.
The third path is only this review's safety/temp plugin. All scratch, home, temp,
archive, snapshot and output files stay under this directory; bytecode generation
is disabled. `G6_CODEX` and `G6_CLAUDE` name a missing program. The plugin blocks
child process starts and socket connections; model lookup is disabled in custom
tests. Ordinary mkdir-based temp fixtures avoid pytest's private-temp ACL changes.
The deferred registry listing is modeled exactly as in the branch tests.

Final custom results (99 cases):

| Revision | Failed | Passed | Sandbox stops |
| --- | ---: | ---: | ---: |
| `e7cf7e96` | 18 | 81 | 0 |
| `8eed8ed2` | 42 | 57 | 0 |

Full logs: `run-e7cf7e96/output.txt`, `run-8eed8ed2/output.txt`.
The additional baseline failures include issues repair 1 fixed; they are not
additional review-2 findings.

## Findings

All test nodes below are in `tests/_review_rescompr2/test_adversarial.py`.
Production line references are to the archived `e7cf7e96` sources.

### F1 — Must-close: malformed episode events escape the research boundary

Representative nodes:

- `test_episode_event_shape_has_ledger_refusal[null-echa_verify_ledger-python]`
- `test_episode_event_shape_has_ledger_refusal[null-echa_verify_ledger-mcp]`
- `test_episode_event_shape_has_ledger_refusal[null-echa_evaluate_claims-python]`
- `test_episode_event_shape_has_ledger_refusal[null-echa_evaluate_claims-mcp]`

The test constructs an episode with the real builder, replaces its events with
`[null]`, and supplies it inside a correctly hash-chained ledger. Both ledger ops
accept this through typed validation. The other parameterizations use `[1]`,
`["event"]` and an object instead of an event list. All 16 cases fail.

Failure lines: Python raises at test line **111**:
`AttributeError: 'NoneType' object has no attribute 'get'`. MCP fails the assertion
at test line **60** because the returned code is `G6_E_INVOKE_FAILED`, rather than
the declared `G6_E_RESEARCH_LEDGER_BROKEN` envelope. Scratch cleanup still passes
in the test's finally block.

Cause: `src/g6/research/component.py:124` screens only the entry/body shape and
standard/vault bodies, passing episode events to the underlying reader.
`src/g6/research/echa/episodes.py:67` calls `event.get` on an unchecked event;
`src/g6/research/component.py:459` omits `AttributeError` from boundary handling.
The MCP generic code also resolves to repair class `none`, instead of the
research ledger code's `person` class.

`8eed8ed2`: **fails all 16**, with the same Python exception/MCP generic code.
This finding is about the reachable component boundary, not a request to change
the underlying Python API.

### F2 — Must-close: a static file at the scratch directory escapes the envelope

Nodes:

- `test_static_file_at_scratch_path_returns_envelope[python]`
- `test_static_file_at_scratch_path_returns_envelope[mcp]`

The test creates an ordinary file at `$G6_HOME/research/scratch`, then invokes
`echa_verify_ledger`. No link, concurrent actor or check/open swap is involved.

Failure lines: Python raises at test line **122**:
`FileExistsError: [WinError 183] Cannot create a file when that file already exists`.
MCP fails at test line **60**, returning `G6_E_INVOKE_FAILED` without the research
result, op label or caller IDs. A known local storage conflict should produce a
stable, labeled refusal. This is not a sandbox denial: fixture setup succeeds,
and the real conflicting file causes the error.

Cause: `src/g6/research/component.py:193` calls `folder.mkdir` after `state_path`
returns; that call's `FileExistsError` is outside storage's `PathRefused`
translation. `src/g6/research/component.py:459` does not catch `OSError`.

`8eed8ed2`: **fails both**, with the same Python exception/MCP generic code.

## Answers to the requested checks

- **(a)** F1 remains an input-triggered escape through both doors. F2 remains a
  static storage escape. Passing custom tests cover all seven real ops, malformed
  nested values in their parameter families, long strings, semantically invalid
  standards, numeric-string/NaN/infinite/huge/bool costs, and Python `Decimal`, int
  subclass and float subclass costs. Extended numeric types are refused in
  Python; JSON serializes int/float subclasses as ordinary numbers. Finite nested
  control data at depths 200 and 950 keeps the research envelope. Unknown ops,
  extra fields and typed invalid Unicode keep `G6_E_INPUT_VALIDATION`.
- **(b)** A fresh import of the complete G6 dependency closure loads the adapter
  and core dependencies, without loading ECHA, AHI or the mission implementation,
  importing a heavyweight model framework, starting a child/network call, or
  creating `G6_HOME`. Research flags remain absent and direct `require_research`
  calls refuse after successful component calls. Prior regressions also cover
  restoration after nested calls/exceptions and isolation from other contexts
  and threads. No new import/opt-in finding reproduced.
- **(c)** With the explicitly deferred registry listing modeled, discovery routes
  to `g6_invoke`, describe/ops match all seven real operations, and all seven
  answer. The shipped corpus, `g6_select`'s handler and MCP repair-block builder
  resolve the five declared research codes to their declared classes:
  `INPUT_INVALID` is `input`; `LEDGER_BROKEN`, `MISSION_FINDINGS`, `NOT_VALIDATED`
  and `RESEARCH_ONLY` are `person`. A successful research-only draft receives no
  refusal repair block. F1/F2 bypass the research codes, producing the generic
  failure instead. Full MCP transport coverage is constrained below.
- **(d)** No additional outside-home write, leftover ledger scratch or `verified`
  output reproduced. Recursive assertions reject verified states anywhere in
  custom result envelopes; a caller-supplied certificate `state=verified` is held
  to `qualified-draft` in its returned view too. Episode-error scratch is removed
  despite the escaping exception. Review 1's static-junction and cleanup
  regressions pass. The explicitly excluded swap race is not reopened.

## Prior-review and shipped regression evidence

```powershell
python tests/_review_rescompr2/run_review.py e7cf7e96 --prior-review -q --tb=short -k 'not underlying and not scratch_link_swap'
python tests/_review_rescompr2/run_review.py e7cf7e96 --shipped -q --tb=short -k 'not mcp'
```

Prior review: **20 passed, 3 deselected**, saved in `run-e7cf7e96/prior-output.txt`.
Its tests are regression evidence only; this review's findings are reproduced by
the new custom tests above.

Shipped component and repair-1 suite selection: **37 passed, 1 expected failure,
31 deselected, 1 safety-guard stop**, saved in `run-e7cf7e96/shipped-output.txt`.
The expected failure is the deferred registry listing.

## Unreproduced suspicions

None promoted to a finding. Passing cases are bounded evidence, not a claim that
every possible nested Python object or filesystem failure has been exercised.

## Tests stopped by the sandbox / review safety constraints

`tests/research/test_research_component.py::test_describe_lists_the_ops_and_the_research_maturity`
was stopped before MCP transport started: Windows asyncio's self-pipe falls back
to `socket.socketpair()` and attempts a loopback `connect`; `review_tmp.py:34`
rejects that connection under the required no-network guard. Its unchanged test
is retained in `snapshot-e7cf7e96/tests/research/test_research_component.py` and the
full failure is in `shipped-output.txt`. This is not a product finding. The custom
tests call the real `invoke_reply` handler synchronously and separately exercise
the selector and repair builder; they do not establish full transport delivery.
No custom test was stopped by WinError 5, an ACL or a safety guard.
