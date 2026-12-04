# SPDX-License-Identifier: Apache-2.0
"""Checks that passed (not findings). Run by explicit path."""
import json
import os
import subprocess
import sys
from collections.abc import Mapping

from g6.harness.workflow import typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path
from tests.workflow.kit import PROJECT, TASK, started
from tests.workflow.w5_contract_fixture import sample

SESSION = "c" * 64
CHILD = """
import sys
from g6.harness.workflow import typed_writer
from g6.harness.workflow.record import ProjectRecord
project, task, run, session = sys.argv[1:5]
record = ProjectRecord(project)
data = dict(event="prompt", input_schema="valid")
out = [typed_writer.append_typed(record, task, run, "hook_observed", session_id=session, phase="unknown", data=data)
       for _ in range(8)]
print(" ".join(f"{r.status}:{r.seq}" for r in out))
"""


def test_three_processes_get_unique_increasing_positions(home):
    record = ProjectRecord(PROJECT)
    runs = [started(record, f"session-{n}") for n in range(3)]
    children = [subprocess.Popen([sys.executable, "-X", "utf8", "-c", CHILD, PROJECT, TASK, run, SESSION],
                                 env=dict(os.environ), stdout=subprocess.PIPE, text=True) for run in runs]
    seqs = []
    for child in children:
        out, _ = child.communicate(timeout=120)
        pairs = [pair.split(":") for pair in out.split()]
        assert [status for status, _ in pairs] == ["written"] * 8, out
        mine = [int(seq) for _, seq in pairs]
        assert mine == sorted(mine)
        seqs += mine
    assert sorted(seqs) == list(range(24))
    held = sorted(e.data["seq"] for e in record.events() if e.data.get("w_version") == 1)
    assert held == list(range(24))
    assert json.loads(session_path(record, SESSION).read_text())["next_seq"] == 24


def test_byte_accounting_equals_the_file(home):
    record = ProjectRecord(PROJECT)
    run = started(record)
    path = record.run_chain(TASK, run).path
    before = path.stat().st_size
    for kind in ("hook_observed", "claim_fingerprint", "budget_snapshot"):
        payload = {k: v for k, v in sample(kind).items() if k not in ("w_version", "session_id", "seq", "phase")}
        assert typed_writer.append_typed(record, TASK, run, kind, session_id=SESSION, phase="unknown",
                                         data=payload).status == "written"
    _events, size = typed_writer._held(record, SESSION)
    assert size == path.stat().st_size - before


def test_hostile_arguments_never_raise(home):
    record = ProjectRecord(PROJECT)
    run = started(record)

    class Bad(Exception):
        def __str__(self):
            raise RuntimeError("no text")

    class Mean(Mapping):
        def __init__(self, inner):
            self.inner = inner

        def __getitem__(self, key):
            return self.inner[key]

        def __len__(self):
            return len(self.inner)

        def __iter__(self):
            raise Bad()

    payload = {k: v for k, v in sample("hook_observed").items() if k not in ("w_version", "session_id", "seq", "phase")}
    cases = [dict(record=None), dict(task=object()), dict(run=["x"]), dict(kind=["hook_observed"]), dict(kind=None),
             dict(session_id=["c"]), dict(phase={"a": 1}), dict(data=Mean(payload)), dict(data=[("event", "prompt")]),
             dict(occurrence_id=7), dict(invocation_id=b"x"), dict(elapsed_ms=True), dict(elapsed_ms=2 ** 53),
             dict(refs=[1]), dict(refs=(object(),)), dict(provenance=["host_observed"]), dict(at=object()),
             dict(at="yesterday"), dict(baseline_sha256=None), dict(artifact_sha256="x" * 64),
             dict(data={**payload, "event": "C:/secret/path.txt"}), dict(data={**payload, 7: 1}),
             dict(data={**payload, "stop_hook_active": None}), dict(data={**payload, "event": float("nan")})]
    for case in cases:
        args = dict(record=record, task=TASK, run=run, kind="hook_observed", session_id=SESSION, phase="unknown",
                    data=payload)
        args.update(case)
        rec = args.pop("record")
        result = typed_writer.append_typed(rec, args.pop("task"), args.pop("run"), args.pop("kind"), **args)
        assert result.status == "missing", case
        assert set(result.missing) <= typed_writer.MISSING_CODES, case
        assert "secret" not in repr(result)
    assert not [e for e in record.events() if e.data.get("w_version") == 1]
    assert not session_path(record, SESSION).exists()
