# fu2 review 3 (bc67b588..24da96e2)

Run with: `python tests/_review_wimpfubfu2r3/run_review.py REV FILE...` on FastMCP 2.14.6. The runner uses one process per file and fresh homes under runs/. Each test has a 60 s kill timer.

## 1. Verdict

**Must-close: yes. There is one finding (R3-F1), and it is pre-existing.** All three repair-3 targets close as claimed: R2-F2a for non-validation failures, R2-F2b, and R2-L1. Repair 3 kept one rule from bf5fffb8 that conflicts with "never 'Invalid tool call'": the middleware tells framework input validation apart from infrastructure failures by the exception's type, not by where the exception came from.

## 2. Findings

| ID | Node | Failure line | Cause | bc67b588 | bf5fffb8 | Class |
|---|---|---|---|---|---|---|
| R3-F1 | `test_middleware_r3.py::test_observer_validation_typed_failure_is_measured[validation]`, `[tool-error-from-validation]`; `test_observer_frame_validation_typed_failure_is_measured[*]`; `test_consent_source_wrapper_validation_failure_is_measured`; `test_other_middleware_validation_typed_failure_is_measured[*]` (8). 13 nodes in all | line 41: `valid request got a raw framework error: Invalid tool call; check the declared arguments.` | `src/g6/mcp/wire.py:79-84` re-raises any downstream `ValidationError`, or any `ToolError` caused by one, whatever its origin. FastMCP re-raises a `ValidationError` unchanged (`fastmcp/tools/tool_manager.py:163`). Consent re-raises downstream failures untagged (`src/g6/mcp/cloud_consent.py:437`). | fails | fails | **must-close** (ruling text), pre-existing |
| R3-L1 | `test_middleware_r3.py::test_fallback_handoff_failure_is_not_a_framework_input_error` | line 189: the reply is "Invalid tool call" | When `prepare()` fails permanently, the fallback calls it again inside `except` (`wire.py:91-92`). That second failure escapes, and the transport masks it. | fails | fails | limit (double fault; masked, nothing private leaks) |
| R3-L2 | `test_roots_hang_r3.py::test_permanently_hung_roots_callback_gets_a_bounded_reply` | line 27: the tool call is still held after 20 s | `cloud_consent.py:220` awaits `session.list_roots()` with no deadline | fails | not run | limit (a client blocks only its own call) |

**R3-F1 detail.** All 13 cases are valid requests that hit an internal failure of `ValidationError` type, not argument validation. The failure was injected into real production dependencies: the observer clock, `_frame_entry`, and consent's source wrapper (`caller_echo`, `cloud_consent.py:72`). That wrapper runs inside `tool.run` but outside `wire_tool`'s handler catch. The failure was also raised from added middleware placed before or after consent, sync and async. The client gets a raw framework error with no code and no envelope. The RuntimeError control, `test_control_runtime_middleware_failure_is_measured`, passes on head. This finding rests on injection: no production component was found that raises `ValidationError` on valid input. bf5fffb8 has the same exemption, so the lead may reclassify it as a limit if bf5fffb8 is the intended benchmark. A fix would decide by origin rather than type: tag framework argument validation at the innermost call, and tag consent wrapper failures.

## 3. Answers

**(a)** Non-validation untagged failures all return the measured, schema-valid `G6_E_META_WORKFLOW_INVALID` envelope with no private marker. This covers the observer, other middleware sync and async, consent, and roots callbacks that are sync, async, time out, return malformed data or carry huge or deep error data. Evidence: r2 `test_middleware.py` (15/16 pass; the one failure is the scope-note probe) and `test_control_runtime_middleware_failure_is_measured`. `ValidationError`-typed failures do not (R3-F1). The wrong-type answers are unchanged: `_review_wimpfubfu2r1/test_inventory.py` gives 139 passed and 5 skipped, and repair2c gives 69 passed and 5 skipped. A hung roots callback is R3-L2.

**(b)** This is closed. I injected each transport setup fault into `install`, once and permanently: huge or deep RuntimeError, ValidationError, ToolError caused by a ValidationError, ExceptionGroup, and an exception whose `__str__` raises. I also injected setup failure on an over-cap request. All 12 cases give capped, masked envelopes with no marker, both with response sanitization and without it. All 12 fail on bc67b588 and bf5fffb8, where the raw marker is echoed.

**(c)** This is closed. I tested plain aliases, two aliases of one function, bound methods, decorators with and without `functools.wraps`, and a different handler sharing the same `__name__`. At cap-1 and at cap, every measure equals the caller's bytes and the default is applied. At cap+1 the request is refused with `measured_bytes` = cap+1. All 18 pass on head; the 12 under/at cases fail on bc67b588. The r2 alias node now fails only with `review_alias needs a concise tool purpose`, because its handler has no docstring. That is the same test-side point as the lead's "wfb r3 correction", not a product gap.

**(d)** This is clean. I sent `job_id` as int, float, bool, null, empty list, empty dict, list, dict and nested list. Each gets the framework's validation answer (sanitized error, no structured content). A string control still reaches the tool. `job_id: str` cannot accept a non-string over JSON, and the observer's finally-accounting uses only repo and task, so skipping the lookup loses no accounting. A string-like object cannot arrive over MCP JSON. w4b4 `invalid_job_id_list` passes (no XPASS).

**(e)** I found no head-only regressions. repair3 gives 13 passed and repair2 gives 4 passed with 2 xfailed. w4b4 `test_review_candidates.py` has 4 failures, and the same 4 fail on bc67b588 in this environment.

**Scope note.** The tag is still a class, not bound to its origin (`wire.py:79`), and the r2 probe still fails. Nothing beyond the note is reachable. On head the tag only matters for `ValidationError`-typed exceptions, and I found no route from MCP arguments that makes consent raise its tag on wrong-typed input before validation. Depth is bounded by `wire_boundary`, and lone surrogates are handled.

## 4. Unreproduced suspicions

- If `_request_key` or the schema store fails after `install` succeeds, the failure reaches the fallback's `prepare` and would escape the same way as R3-L1. I did not test this because it needs a module-wide patch that also breaks `_send_response`.
- `context.fastmcp_context.session` raising something other than `AttributeError` or `RuntimeError`, and `server.get_tool` failing, both happen outside the protected block (`wire.py:43-46`). I found no production trigger.

## 5. Sandbox

The sandbox stopped no test. Every run used the sandbox disabled, as the brief requires.
