"""Offline separate-process harness actor. Never executes a host or model."""
import os
from pathlib import Path
import sys
import json
import time
from contextlib import contextmanager
from dataclasses import replace
from types import ModuleType

exported = Path(os.environ["W4CR3_EXPORT"])
sys.path[:0] = [str(exported / "src"), str(exported)]
tests = ModuleType("tests")
tests.__path__ = [str(exported / "tests")]
sys.modules["tests"] = tests

import pytest
from tests.harness import test_improvement as T
from tests.workflow.test_typed_writer_units import memory_writer
from tests._review_w4cr3.test_probes import two_stage_workflow

base, action, mutation, decision, *extra = sys.argv[1:]
with pytest.MonkeyPatch.context() as patch:
    memory_patch = pytest.MonkeyPatch()
    memory = memory_writer.__wrapped__(memory_patch)
    s = T.session.__wrapped__(memory, patch, Path(base))
    made = two_stage_workflow(s) if action == "move" else T.entry(s.imp)
    surface = T.surface(s.imp, made)
    if action == "approve":
        from g6.harness.workflow.record import ProjectRecord
        memory_patch.undo()
        run, index = extra
        folder = Path(mutation)
        record = ProjectRecord(s.frame.boundary.record.project)
        s.frame._boundary = replace(s.frame.boundary, record=record, run=run)
        s.frame._baseline = s.frame._previous = None
        assert s.frame.snapshot("before").snapshot.status == "written"
        harness = surface.harness(s.imp.WORKFLOW)
        operation = harness._operation
        @contextmanager
        def barrier():
            with operation():
                yield
            (folder / f"ready-{index}").write_text("ready", encoding="ascii")
            deadline = time.monotonic() + 25
            while not (folder / "go").exists():
                assert time.monotonic() < deadline, "barrier not released"
                time.sleep(0.02)
        patch.setattr(harness, "_operation", barrier)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
        (folder / f"result-{index}").write_text(json.dumps({"pid": os.getpid(), "status": got.status}))
    elif mutation == "activation":
        got = surface.approve(s.imp.WORKFLOW, decision, session="reviewer", answer="Ada")
        assert got["code"] == "G6_E_META_ACTIVATED", got
    else:
        got = surface.rollback(s.imp.WORKFLOW, 0, answer="Ada")
        assert got["code"] == "G6_E_META_ROLLED_BACK", got
    memory_patch.undo()
