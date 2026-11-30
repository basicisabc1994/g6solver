# SPDX-License-Identifier: Apache-2.0
"""Byte-exact source observations; neither entailment nor scope authority."""
from __future__ import annotations

from g6.core.cloud_consent import sha256
from g6.harness.workflow import typed_schema, typed_writer
from g6.harness.workflow_boundary import EventBoundary


def check(source: bytes, quote: bytes, offset: int) -> bool:
    """Match only the bytes at a nonnegative byte offset, without decoding."""
    return (type(source) is bytes and type(quote) is bytes and type(offset) is int
            and 0 <= offset <= len(source) and source[offset:offset + len(quote)] == quote)


def record(boundary: EventBoundary, source: bytes, quote: bytes, offset: int, source_class: str, *,
           artifact_sha256: str, requirement_sha256: str | None = None) -> typed_writer.WriteResult:
    """Observe a quote against the host's reviewed patch; retain no text in the event."""
    if not typed_schema.accepts("H", artifact_sha256):
        return typed_writer.WriteResult("missing", missing=("envelope_invalid",))
    if type(source) is not bytes or type(quote) is not bytes:
        return typed_writer.WriteResult("missing", missing=("field_type",))
    data = dict(source_sha256=sha256(source), quote_sha256=sha256(quote), offset=offset, length=len(quote),
                match=check(source, quote, offset), source_class=source_class)
    if requirement_sha256 is not None:
        data["requirement_sha256"] = requirement_sha256
    return typed_writer.append_typed(boundary.record, boundary.task, boundary.run, "source_checked",
        session_id=boundary.session_id, phase=boundary.phase, invocation_id=boundary.invocation_id,
        artifact_sha256=artifact_sha256, data=data)
