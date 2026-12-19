1. **Verdict: not clean against the claimed contract.** Two must-close gaps and one cap-edge limit reproduced on `cf6957d9`. All three also exist at `cf3ad6f2`; no newly introduced regression against that base was reproduced.

Tests and the snapshot runner are under `tests/_review_wimpfubfu2r1/`. Each test has a 45-second hard timeout. Results were observed with installed FastMCP **3.4.2**, using the inventory compatibility adapter; **2.14.6 remains unverified**.

2. **Findings**

All nodes below are in `test_edges.py`.

| Finding | Failing node(s) and failure line | Cause at head | `cf3ad6f2` | `8fbc8bd1` | Classification |
|---|---|---|---|---|---|
| Retained-row preflight does not cover the bytes subsequently decoded | `test_growth_after_preflight_is_bounded_before_decode[fresh]` and `[held]`; line **93**: decoder receives a **1,048,894-byte** row, exceeding the 1,048,576-byte cap | `src/g6/metaharness/store.py:236` checks separately from the open at **238**; `api.py:460` likewise checks separately from the head decoder at **462** | Fails | Fails | **Must-close** |
| Middleware exceptions escape the envelope boundary | `test_real_client_roots_error_is_a_measured_envelope`; line **150**, failing assertion at **42**. Also `test_middleware_exception_has_bounded_envelope`, line **131**. Both receive raw **���Invalid tool call; check the declared arguments.���**, with no structured envelope | `src/g6/mcp/cloud_consent.py:448` obtains client roots outside the handler guard; `src/g6/mcp/wire.py:64` rethrows the exception | Fails | Fails | **Must-close** |
| Framework defaults cause false refusal at exactly the cap | `test_exact_cap_input_is_not_refused_by_added_wrapper_bytes[g6_find]`; line **240**. Caller arguments measure **1,048,576**, but the handler guard measures **1,048,586** after adding `limit=5`. An explicit-default request measuring exactly the cap reaches the producer | `src/g6/metaharness/surface.py:129` remeasures framework-expanded arguments; default declared at `src/g6/mcp/__init__.py:303` | Fails | Passes | **Limit**: availability edge |

The growth tests deterministically append between preflight and the real consumer; they retain the production scanner and decoder. The client-roots reproduction uses a real MCP roots callback returning an error.

3. **Answers to (a)���(e)**

- **(a):** All **72 registered tools** passed oversized argument tests. Every declared field received oversized string, list and nested-object values; aggregate requests also covered null, numeric and boolean wrong types. Refusals passed registered output-schema and full-envelope checks. Under-cap wrong-type checks passed on **67 tools**, matching `cf3ad6f2`; five tools had no applicable typed arguments. The exact-cap exception is listed above.
- **(b):** Stable oversized rows are refused before decoding and retain byte counts. Truncated-file and directory controls return safe MCP refusals. Growth between preflight and consumption defeats ordering, as reproduced above. Symlink coverage was blocked.
- **(c):** Sync and async-consent handler exceptions with huge text and deeply attached data pass the shared outbound measure on head. Middleware exceptions still escape as raw errors.
- **(d):** All **20 selected repair regressions**, including repair2d, passed. Five additional state controls passed: all three public ledger writers reject writes through the empty view, valid state still records evaluation, and a new surface recovers after retained bytes are repaired. The F4 fixture targets exactly the three named parameter sets.
- **(e):** Three credit controls passed, covering complete-record binding and demotion revocation after store replay. No additional credit finding was reproduced.

4. **Unreproduced or excluded suspicions**

The catalogue preservation probe fails on head and both bases. On head it receives a schema-conforming consent refusal without the retained built-in results. Independence from the explicitly excluded FastMCP 3 behavior is **not established**, so I have not counted it as a finding.

5. **Tests the sandbox stopped**

`test_edges.py::test_retained_damage_is_safe_mcp_refusal[symlink]` stopped at line **111** with **WinError 1314**, insufficient symlink privilege. The test remains retained.

Fresh combined head run: **172 passed, 7 failed, 5 skipped**. The failures comprise five finding nodes, the blocked symlink case, and the excluded catalogue probe. Production files remain unchanged; no commits were made.
