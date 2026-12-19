"""Offline worker for the two-project first-journal-write race."""
from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import time
from types import ModuleType

exported = Path(os.environ["W4CFUR1_EXPORT"])
sys.path[:0] = [str(exported / "src"), str(exported)]
tests = ModuleType("tests")
tests.__path__ = [str(exported / "tests")]
sys.modules["tests"] = tests

import pytest
from g6.harness.workflow.record import ProjectRecord
from tests.harness import test_improvement as T
from tests.workflow.test_typed_writer_units import memory_writer

base, barrier_dir, decision, project, run, session_id, index = sys.argv[1:]
folder = Path(barrier_dir)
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
    operation = harness._operation

    @contextmanager
    def barrier():
        with operation():
            yield
        (folder / f"ready-{index}").write_text("ready", encoding="ascii")
        deadline = time.monotonic() + 30
        while not (folder / "go").exists():
            assert time.monotonic() < deadline, "barrier not released"
            time.sleep(0.02)

    patch.setattr(harness, "_operation", barrier)
    got = s.imp.approve(decision, frame=s.frame, harness=harness)
    (folder / f"result-{index}").write_text(json.dumps({"pid": os.getpid(), "status": got.status}))
