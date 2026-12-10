# SPDX-License-Identifier: Apache-2.0
"""Apply the wire guard to every registration without changing published tools."""
from functools import wraps


def install(server) -> None:
    """Install after consent's registration adapter, before the first tool.

    Consent still snapshots and enriches guarded handler results. Its final
    snapshot needs its own egress check before it is hashed for disclosure.
    """
    if getattr(server, "_g6_wire_tools", False):
        return
    from g6.metaharness.surface import wire_tool

    original = server.tool

    @wraps(original)
    def tool(*args, **kwargs):
        if args and callable(args[0]):
            return original(wire_tool(args[0]), *args[1:], **kwargs)
        decorator = original(*args, **kwargs)
        return lambda handler: decorator(wire_tool(handler))

    server.tool = tool
    server._g6_wire_tools = True
