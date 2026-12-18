"""End an interpreter after a real original-project event, before its state row."""
from dataclasses import replace
import os
from pathlib import Path
import sys
from types import ModuleType

exported = Path(os.environ["W4CFUR2_EXPORT"])
sys.path[:0] = [str(exported / "src"), str(exported)]
tests = ModuleType("tests")
tests.__path__ = [str(exported / "tests")]
sys.modules["tests"] = tests

import pytest
from g6.harness.workflow.record import ProjectRecord
from tests.harness import test_improvement as T
from tests.workflow.test_typed_writer_units import memory_writer

base, decision, project, run, session_id, point = sys.argv[1:]
with pytest.MonkeyPatch.context() as patch:
    memory_patch = pytest.MonkeyPatch()
    memory = memory_writer.__wrapped__(memory_patch)
    s = T.session.__wrapped__(memory, patch, Path(base))
    memory_patch.undo()
    record = ProjectRecord(project)
    s.frame._boundary = replace(s.frame.boundary, record=record, run=run, session_id=session_id)
    s.frame._baseline = s.frame._previous = None
    assert s.frame.snapshot("before").snapshot.status == "written"
    harness = T.surface(s.imp, T.entry(s.imp)).harness(s.imp.WORKFLOW)
    append_row, append_event = s.imp._StateLedger.append, record.append

    def die_row(ledger, kind, ident, body):
        if kind == "approval":
            os._exit(73)
        return append_row(ledger, kind, ident, body)

    def die_event(event):
        result = append_event(event)
        if event.kind == "candidate_approval":
            os._exit(73)
        return result

    if point == "completed":
        patch.setattr(s.imp._StateLedger, "append", die_row)
    else:
        patch.setattr(record, "append", die_event)
    s.imp.approve(decision, frame=s.frame, harness=harness)
    raise AssertionError("the interpreter did not reach the crash point")
