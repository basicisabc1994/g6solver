# SPDX-License-Identifier: Apache-2.0
"""Apply the wire guard to every registration without changing published tools."""
from copy import deepcopy
from functools import wraps

from g6.invariants import ERROR_CODE_PATTERN


def _refusal_schema(tool):
    """Keep wrapped ordinary results while admitting the shared refusal envelope."""
    schema = getattr(tool, "output_schema", None)
    if schema and schema.get("x-fastmcp-wrap-result"):
        schema = deepcopy(schema)
        code = {"type": "string", "pattern": ERROR_CODE_PATTERN.pattern}
        refusal = {"type": "object", "properties": {
            "completion_state": {"const": "blocked-escalated"}, "code": code},
            "required": ["completion_state"]}
        schema["properties"]["result"] = {"anyOf": [schema["properties"]["result"], refusal]}
        # An explicit property also admits the code if additional keys are forbidden.
        schema["properties"]["code"] = code
        tool.output_schema = schema
    return tool


def install(server) -> None:
    """Install after consent's registration adapter, before the first tool.

    Consent still snapshots and enriches guarded handler results. Its final
    snapshot needs its own egress check before it is hashed for disclosure.
    """
    if getattr(server, "_g6_wire_tools", False):
        return
    from g6.metaharness.surface import _blocked, _wire_caller, wire_boundary, wire_tool
    from g6.metaharness.schema import WORKFLOW_INVALID
    from g6.mcp.cloud_consent import MiddlewareFailure, _is_consent_failure
    from fastmcp.server.middleware import Middleware
    from fastmcp.tools.tool import ToolResult
    from fastmcp.exceptions import ToolError
    from pydantic import ValidationError
    from g6.mcp.consent_transport import install as install_transport, refusal_content, _request_key, prepare

    class OutputSchema(Middleware):
        async def on_call_tool(self, context, call_next):
            try:
                session = context.fastmcp_context.session
            except (AttributeError, RuntimeError):
                session = None
            tool = await server.get_tool(context.message.name)
            supported, key, downstream = False, None, False
            try:
                # Middleware receives the caller's arguments before FastMCP's
                # type validation or transport setup. Setup exceptions must also
                # become measured host envelopes before any framework echo.
                refused = wire_boundary(context.message.arguments or {})
                supported = install_transport(session) if session is not None else False
                if supported:
                    key = _request_key(context.fastmcp_context.request_context.request_id)
                    # Request/session scoped, including concurrent calls and stream clones.
                    # This is an output contract, never disclosure authority.
                    session._g6_output_schemas[key] = tool.output_schema
                if refused is not None:
                    result = ToolResult(structured_content=refusal_content(refused, tool.output_schema))
                    if supported:
                        # This fresh boundary envelope contains only host text,
                        # minted ids and counts. No producer or input is disclosed.
                        prepare(session, context.fastmcp_context.request_context.request_id, result, ())
                    return result
                # Published aliases share the wrapped function's canonical name.
                # Keep its caller measurement rather than remeasuring defaults.
                canonical = getattr(getattr(tool, "fn", None), "__name__", context.message.name)
                token = _wire_caller.set((canonical, deepcopy(context.message.arguments or {})))
                try:
                    downstream = True
                    result = await call_next(context)
                finally:
                    _wire_caller.reset(token)
            except Exception as exc:
                # Preserve the framework's input validation path. Consent tags
                # its own validation-shaped failures; setup never validates tool
                # arguments. All other recoverable failures get a safe envelope.
                # A foreign use of the exported class follows the framework's
                # error path. Only ConsentEgress can mint the exemption marker.
                if downstream and not _is_consent_failure(exc) and (
                        isinstance(exc, (MiddlewareFailure, ValidationError)) or (
                            isinstance(exc, ToolError) and isinstance(exc.__cause__, ValidationError))):
                    if supported:
                        session._g6_output_schemas.pop(key, None)
                    raise
                refused = _blocked(WORKFLOW_INVALID, "the tool middleware failed; exception detail withheld",
                                   "Retry the request after restoring the client and consent state.")
                measured = wire_boundary(refused)
                if measured is not None:
                    refused = measured
                result = ToolResult(structured_content=refusal_content(refused, tool.output_schema))
                if supported:
                    prepare(session, context.fastmcp_context.request_context.request_id, result, ())
            except BaseException:
                if supported:
                    session._g6_output_schemas.pop(key, None)
                raise
            if not supported:
                # Consent's fail-closed fallback has no installed response handoff.
                result.structured_content = refusal_content(result.structured_content, tool.output_schema)
            return result

    # Outside consent, so even a refusal before the producer has its own schema.
    if hasattr(server, "middleware"):
        server.middleware.insert(0, OutputSchema())

    original = server.tool

    @wraps(original)
    def tool(*args, **kwargs):
        if args and callable(args[0]):
            return _refusal_schema(original(wire_tool(args[0]), *args[1:], **kwargs))
        decorator = original(*args, **kwargs)
        return lambda handler: _refusal_schema(decorator(wire_tool(handler)))

    server.tool = tool
    server._g6_wire_tools = True
