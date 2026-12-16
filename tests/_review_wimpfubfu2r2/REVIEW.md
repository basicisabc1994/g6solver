# 1. Verdict

**Not clean against the stated boundary contract: two must-close gaps and one registration-alias availability limit reproduced on `2677c9ce`.** The valid-input middleware gap was closed at `bf5fffb8` and reopened by the correction. The transport-setup gap and alias limit also fail at both requested bases. No counted finding is new relative to `da9ea477`.

All finding tests are original to this directory and were run against production loaded from `git archive REV src tests pyproject.toml`. No production files were edited. No commits, network requests or model calls were made. Homes, settings and temporary state are redirected inside this directory. Every case has a 45-second process-kill timer; new MCP calls also have bounded waits.

**Environment qualification:** installed FastMCP is **3.4.2**, not the lane's **2.14.6**. Only the known listing adapter is bypassed, with a `get_tools` compatibility helper. Registrations, argument validation, consent, wire middleware and transport remain production. These results do not establish execution on 2.14.6; the version mismatch itself is not a finding.

# 2. Findings

Paths below are repository-relative. Cause lines refer to `2677c9ce`.

| ID | Failing test node and failure line | Cause | `da9ea477` | `bf5fffb8` | Classification |
|---|---|---|---|---|---|
| R2-F2a | `test_middleware.py::test_production_observer_failure_is_measured[clock]` and `[frame]`: line **101**, failing assertion at **33**; valid requests receive `is_error=True`, `structured_content=None`, and `Invalid tool call; check the declared arguments.` | `src/g6/mcp/wire.py:72` rethrows every non-`MiddlewareFailure`. The production observer's clock and frame entry are at `src/g6/mcp/workflow.py:313` and **329**. Consent deliberately leaves downstream failures untagged at `src/g6/mcp/cloud_consent.py:437`. | **Fail** | **Pass** | **Must-close:** valid-input infrastructure failures need a measured, schema-shaped envelope while malformed inputs keep their validation answer. |
| R2-F2b | `test_middleware.py::test_transport_install_failure_is_measured`: line **143**, `transport setup echoed 1320000 diagnostic bytes before the wire measure`; cap is **1048576**. The response is a raw MCP error containing the injected private marker. | `src/g6/mcp/wire.py:44` calls `install_transport` outside the protected block, before ingress measurement at **54**. Failure also precedes installation of `src/g6/mcp/consent_transport.py:455`'s response sanitization. | **Fail** | **Fail** | **Must-close:** recoverable transport-setup exceptions bypass both measurement and exception-detail withholding. |
| R2-L1 | `test_admission.py::test_registered_name_alias_uses_caller_measure`: line **143**, `caller=1048576, measures=[1048576, 1048586]`; handler is not reached. An explicit-default exact-cap control reaches the same handler first. | `src/g6/metaharness/surface.py:135` recognizes caller context only when the published tool name equals `handler.__name__`. An alias falls through to framework-expanded arguments at **137**. | **Fail** | **Fail** | **Limit:** an additional tool registered through the production adapter with `name='review_alias'` still has the default-expansion edge. No aliased tool was identified in the current 72-tool production inventory. |

R2-F2a also reproduces with an added downstream middleware, both synchronous and asynchronous, immediately before or after consent:

- `test_middleware.py::test_other_middleware_failure_is_measured[sync-before-consent]`
- `test_middleware.py::test_other_middleware_failure_is_measured[sync-after-consent]`
- `test_middleware.py::test_other_middleware_failure_is_measured[async-before-consent]`
- `test_middleware.py::test_other_middleware_failure_is_measured[async-after-consent]`

All four fail at line **125**, through assertion **33**, on head and `da9ea477`; all pass at `bf5fffb8`. They support the same finding, rather than four additional findings.

The observer probes inject failures into real production dependencies; the observer itself is unchanged. The transport probe makes the real installation dependency throw once, leaving the transport and framework error rendering intact. It establishes the exception-boundary gap under that fault, not a demonstrated remote way to make installation throw.

Reproduce the complete new suite on each revision:

```text
python tests/_review_wimpfubfu2r2/run_review.py 2677c9ce test_middleware.py test_admission.py
python tests/_review_wimpfubfu2r2/run_review.py da9ea477 test_middleware.py test_admission.py
python tests/_review_wimpfubfu2r2/run_review.py bf5fffb8 test_middleware.py test_admission.py
```

| Revision | Passed | Failed | Skipped | Sanitized log |
|---|---:|---:|---:|---|
| `2677c9ce` | 162 | 9 | 5 | `result-2677c9ce-e3053925.txt` |
| `da9ea477` | 153 | 18 | 5 | `result-da9ea477-e3053925.txt` |
| `bf5fffb8` | 165 | 6 | 5 | `result-bf5fffb8-e3053925.txt` |

Head's nine failed nodes comprise six R2-F2a nodes, R2-F2b, R2-L1, and the trusted-process tag scope probe described below. Base-only failures of repaired roots/default/validation cases are controls, not new findings.

# 3. Answers to (a)-(e)

**(a) Middleware layers.** Real roots callbacks raising synchronously, asynchronously or with `TimeoutError`, and malformed roots returns, now produce schema-valid full envelopes with `G6_E_META_WORKFLOW_INVALID`, bounded bytes and no private marker. Consent-internal `ValidationError`, `ExceptionGroup`, huge exception text and deeply attached data also pass. A callback held temporarily on an event remains pending, then returns a measured refusal when released to raise a timeout. This does not establish an automatic server deadline for a permanently hung callback. Valid-input observer and other middleware failures still escape as raw framework errors (R2-F2a). Initial transport setup can additionally echo oversized private exception text (R2-F2b).

**(b) Caller size and validation.** All **72 production tools** pass the new oversized nested-object/list inventory checks, including wrong types and tools with no declared arguments. Each declared field is tested; refusals retain the exact canonical caller byte count. Nested and unhashable under-cap wrong types keep the sanitized framework error, with no structured success envelope, on **67 tools**; five have no applicable typed field. `metaharness_job` is included. The original review-1 inventory also passes **139 cases**, with **5 skipped**.

`g6_find` requests at cap minus one, exactly cap and cap plus one behave correctly with omitted and explicit defaults. Wrong-typed `g6_find.query` and `metaharness_job.job_id` at those three sizes retain validation at/below cap and measured refusal above it. Undeclared fields, including an alias-like extra key, keep `G6_E_INPUT_VALIDATION` at/below cap and are measured first above it. Actual registered-name aliases retain the limited default-expansion defect R2-L1.

**(c) Tag provenance.** Consent's own failures in the tested paths are tagged, including an internal Pydantic validation exception. The tag is an exported exception class, not an origin-bound token. `test_middleware.py::test_only_consent_can_tag_a_middleware_failure` fails at line **159**: foreign in-process middleware raising that class becomes an ordinary G6 refusal before malformed `g6_find.query` reaches validation. It fails on head and `bf5fffb8`, and passes on `da9ea477` (which has no such class and returns a raw error). Cause: the `isinstance` decision at `wire.py:72` accepts the class regardless of origin. **This is a retained scope observation, not an additional must-close finding:** the probe installs trusted Python middleware; no MCP-argument route to forge the class is established. Conversely, the genuinely untagged valid-input failures are counted in R2-F2a.

**(d) Repair tests and F1 fixture.** The repair-2 file gives **4 passed, 2 strict xfailed**, and repair-2c gives **69 passed, 5 skipped**. The latter covers the intended validation correction, but does not distinguish a valid request suffering an untagged infrastructure failure. The F2 tests cover consent/client-roots failures; they do not cover the observer or initial transport installation. The F3 tests cover `g6_find` defaults, but not a registered-name alias.

The `44b1d734` change adds only the `declared_mcp_grants` fixture dependency. It uses the repository's real accepting-dialog grants and preserves production admission, transport, assertions and parameters. The strict growth marker applies only to `test_growth_at_real_consumer_is_bounded_before_decode[fresh]` and `[held]`, naming the issuance entry. Running those nodes with `--runxfail` fails at line **101**, `over-cap bytes reached the decoder`, on both parameter sets; neither fails on consent first. No wider xfail masking was observed. The held patch itself is not present in this worktree/archive, so its efficacy was not independently tested. The known F1 is not reported again.

**(e) Earlier claims and credit.** Selected prior evidence remains green: **47 passed, 5 known xfailed** across fu reviews 1-3 and the non-installer review-4 cases; **18 passed** across review-1 edge controls and fu2 repair-1/repair-1c; **8 passed** for review-1 state and credit controls. These include complete candidate/proposal binding, foreign-scope credit rejection, demotion replay, pre-decoder retained/saved size checks, deep/non-JSON output refusals and plain-registry installation. No additional credit or preservation regression reproduced. The concrete reopened behavior is R2-F2a relative to `bf5fffb8`.

# 4. Unreproduced suspicions and limits of evidence

- An automatic bounded response to a permanently hung roots callback is not established. The retained event-controlled test verifies recovery after release; it makes no arbitrary latency requirement.
- Native FastMCP 2.14.6 behavior remains unexecuted in this environment. No compatibility finding is counted.
- The held certificate-bound ledger patch could not be evaluated because its bytes are absent. No claim is made that it would fail to close the two known growth cases.
- No remote exception-class forgery, additional production registration alias, or further credit flaw was reproduced. The trusted-middleware tag observation and custom registration alias have the narrower scope stated above.
- Known installer, consent-replacement issuance, catalogue exclusion, saved-document double-decode and rejected-demotion limits are not re-reported.

# 5. Tests the sandbox stopped

**None in the final runs.** The already-known symlink-privilege case was deliberately deselected, not retried or counted as a finding. No test hit the hard timeout. An initial older-regression collection attempt failed because its sibling import path was absent; the runner's snapshot-only path was corrected and the same selected regressions then completed successfully. That collection error is retained in its sanitized log and is not a product finding.
