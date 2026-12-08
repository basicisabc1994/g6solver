"""A genuinely separate approval process, with the existing in-memory typed sink.

Harness store, receipts, improvement ledger and ALL their OS mutexes are real and
shared. Only review execution, protected scans, home-copy and event storage use
the repository's existing offline test kit (same seams as repair2).
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys
import time
from types import ModuleType

exported = Path(os.environ["W4CR2_EXPORT"])
sys.path[:0] = [str(exported / "src"), str(exported)]
tests = ModuleType("tests")
tests.__path__ = [str(exported / "tests")]
sys.modules["tests"] = tests

import pytest
from tests.harness import test_improvement as T
from tests.workflow.test_typed_writer_units import memory_writer

base, decision, folder, index = sys.argv[1:]
folder = Path(folder)
with pytest.MonkeyPatch.context() as patch:
    memory = memory_writer.__wrapped__(patch)
    s = T.session.__wrapped__(memory, patch, Path(base))
    made = T.entry(s.imp)
    harness = T.surface(s.imp, made).harness(s.imp.WORKFLOW)
    assert not isinstance(harness, dict), harness
    operation = harness._operation
    @contextmanager
    def synchronized():
        with operation():
            yield
        (folder / f"ready-{index}").write_text("ready", encoding="ascii")
        deadline = time.monotonic() + 25
        while not (folder / "release").exists():
            assert time.monotonic() < deadline, "parent did not release barrier"
            time.sleep(0.02)
    patch.setattr(harness, "_operation", synchronized)
    got = s.imp.approve(decision, frame=s.frame, harness=harness)
    result = dict(pid=os.getpid(), status=got.status,
                  events=[dict(event_id=e.event_id, **e.data) for e in T.typed(s, "candidate_approval")])
    (folder / f"result-{index}.json").write_text(json.dumps(result), encoding="utf-8")
