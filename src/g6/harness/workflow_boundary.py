# SPDX-License-Identifier: Apache-2.0
"""Caller-supplied attribution for foundation events; no product wiring or other write path."""
from dataclasses import dataclass
from collections.abc import Mapping

from g6.harness.workflow import typed_writer
from g6.harness.workflow.record import ProjectRecord


@dataclass(frozen=True)
class EventBoundary:
    record: ProjectRecord
    task: str
    run: str
    session_id: str
    phase: str
    invocation_id: str | None = None

    def write(self, kind: str, data: Mapping) -> typed_writer.WriteResult:
        return typed_writer.append_typed(self.record, self.task, self.run, kind, session_id=self.session_id,
                                         phase=self.phase, invocation_id=self.invocation_id, data=data)
