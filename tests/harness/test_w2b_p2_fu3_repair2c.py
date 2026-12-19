# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Fast review readings require a durable invocation link, including after restart."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from g6.harness import session_frame
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import record, typed_writer
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401


@pytest.fixture(autouse=True)
def isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def readings(disk, held=None):
    boundary = disk.frame.boundary
    return session_frame.effective_review_meters(held or disk.held, boundary.task, boundary.run)


def fast(events):
    return [e for e in events if e.kind == "budget_snapshot" and e.data["scope"] == "review"
            and e.data["max_requests"] == FAST_REVIEW.requests]


def assert_slow(disk, reply):
    scope = disk.host.observations[-1]
    assert scope.mode == "slow" and scope.budget.ceilings == SLOW_REVIEW
    assert scope.invoked is None and scope.mode_result is None
    assert scope.record_error == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert "unproven mode acknowledgement was ignored" in str(reply.get("warning_card"))
    assert not [e for e in disk.events() if e.kind == "review_invoked"]


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault", ["false", "raises"])
def test_provisional_refused_before_any_fast_snapshot(disk, monkeypatch, door, fault):
    disk.host.mount("fast")
    attempted = []

    def annotate(event):
        attempted.append(event.data)
        if fault == "raises":
            raise OSError("label unavailable")
        return False

    monkeypatch.setattr(disk.held, "annotate", annotate)
    reply = disk.invoke(door)
    assert_slow(disk, reply)
    assert attempted == [dict(target=disk.host.observations[-1].competence.event_id,
                              note="PROVISIONAL", by="g6.review")]
    assert not fast(disk.events())


def inject_late_duplicate(disk, monkeypatch):
    decisions, injected = [], []

    def append(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            decisions.append((args, kwargs))
        if args[3] == "budget_snapshot" and not injected:
            injected.append(REAL_APPEND(*decisions[0][0], **decisions[0][1]).event_id)
        return result

    monkeypatch.setattr(typed_writer, "append_typed", append)


def fresh_process(disk):
    boundary = disk.frame.boundary
    script = (
        "import json,sys; from g6.harness.session_frame import effective_review_meters; "
        "from g6.harness.workflow.record import ProjectRecord; "
        "events,status=effective_review_meters(ProjectRecord(sys.argv[1]),sys.argv[2],sys.argv[3]); "
        "print(json.dumps([[e.event_id for e in events],status]))"
    )
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run([sys.executable, "-X", "utf8", "-c", script,
        disk.held.project, boundary.task, boundary.run], env=env, capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("fault", ["false", "raises", "all-writes"])
def test_discard_refused_is_void_on_later_reads_and_restart(disk, monkeypatch, door, fault):
    disk.host.mount("fast")
    annotate = disk.held.annotate
    append = disk.held.append
    refused = []

    def labels(event):
        if event.data["note"] == "PROVISIONAL":
            return annotate(event)
        refused.append(event.event_id)
        if fault in ("raises", "all-writes"):
            raise OSError("discard unavailable")
        return False

    def writes(event):
        if fault == "all-writes" and refused:
            raise OSError("record unavailable")
        return append(event)

    monkeypatch.setattr(disk.held, "annotate", labels)
    monkeypatch.setattr(disk.held, "append", writes)
    inject_late_duplicate(disk, monkeypatch)
    reply = disk.invoke(door)
    assert_slow(disk, reply)
    assert refused and fast(disk.events())
    assert not [e for e in disk.held.annotations(disk.frame.boundary.task)
                if e.data.get("note") == "DISCARDED"]
    for held in (disk.held, record.ProjectRecord(disk.held.project)):
        for _ in range(2):
            effective, status = readings(disk, held)
            assert status is None and not fast(effective)
    ids, status = fresh_process(disk)
    assert status is None and not set(ids) & {e.event_id for e in fast(disk.events())}


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_healthy_receipt_precedes_snapshot_and_link_commits_meter(disk, monkeypatch, door):
    disk.host.mount("fast")
    annotate, append = disk.held.annotate, disk.held.append
    order = []

    def labels(event):
        order.append(event.data["note"])
        return annotate(event)

    def writes(event):
        order.append(event.kind)
        return append(event)

    monkeypatch.setattr(disk.held, "annotate", labels)
    monkeypatch.setattr(disk.held, "append", writes)
    reply = disk.invoke(door)
    assert route(reply)["mode"] == "fast"
    assert order.count("PROVISIONAL") == 1
    assert order.index("PROVISIONAL") < order.index("budget_snapshot") < order.index("review_invoked")
    labels = disk.held.annotations(disk.frame.boundary.task)
    assert [e.data["note"] for e in labels] == ["PROVISIONAL"]
    effective, status = readings(disk)
    assert status is None and fast(effective) == fast(disk.events())
    assert len({e.data["meter_id"] for e in effective}) == 1


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("chain_kind", ["run", "annotations"])
def test_unreadable_chain_returns_void_and_status(disk, door, chain_kind):
    disk.host.mount("fast")
    disk.invoke(door)
    boundary = disk.frame.boundary
    chain = (disk.held.run_chain(boundary.task, boundary.run) if chain_kind == "run"
             else disk.held.annotation_chain(boundary.task)).path
    original = chain.read_bytes()
    try:
        chain.write_bytes(original[:-10])
        effective, status = readings(disk)
        assert effective == () and status == "G6_E_WORKFLOW_RECORD_UNREADABLE"
        assert fresh_process(disk) == [[], "G6_E_WORKFLOW_RECORD_UNREADABLE"]
    finally:
        chain.write_bytes(original)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_stop_at_link_leaves_fast_meter_void_after_restart(disk, monkeypatch, door):
    disk.host.mount("fast")
    append = disk.held.append

    def stopped(event):
        if event.kind == "review_invoked":
            raise KeyboardInterrupt("stop before durable link")
        return append(event)

    monkeypatch.setattr(disk.held, "append", stopped)
    with pytest.raises(KeyboardInterrupt):
        disk.invoke(door)
    assert fast(disk.events())
    effective, status = readings(disk)
    assert status is None and not fast(effective)
    assert fresh_process(disk) == [[], None]


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_stop_at_provisional_escapes_without_snapshot(disk, monkeypatch, door):
    disk.host.mount("fast")

    def stopped(event):
        raise KeyboardInterrupt("stop at write-ahead label")

    monkeypatch.setattr(disk.held, "annotate", stopped)
    with pytest.raises(KeyboardInterrupt):
        disk.invoke(door)
    assert not fast(disk.events())
    assert session_frame._REVIEW.get() is None


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_legacy_sink_without_annotations_keeps_fast_link(rig, door):
    from g6.harness import control
    from g6.mcp import review_reply

    rig.mount("fast")
    with session_frame.use(rig.frame):
        if door == "python":
            with control.reviewing("stop", rig.root, "HEAD", "Review routing"):
                reply = rig.evaluate(rig.root)
        else:
            reply = review_reply.review(rig.root, base="HEAD", task="Review routing", requirements=[])
    scope = rig.observations[-1]
    assert scope.mode == "fast" and scope.invoked is not None
    assert scope.budget.ceilings == FAST_REVIEW
    assert route(reply) == dict(router="trained", mode="fast", reason="measured_cost",
                               policy_sha256=route(reply)["policy_sha256"])
    assert scope.record_error is None


# LEAD NOTE 2026-12-11 (w2bp2fu3 r3): want1 restated. Per the F1 ruling a link proves "not discarded" only
# if it is this review's own original fast-mode link (bound to its mode_event and digest). This link has
# no mode_event, so it is void: its fast snapshots are not effective meters, as with no link at all.
@pytest.mark.parametrize("linked,discarded,session,slow,want", [
    (False, False, "a", False, []),
    (True, False, "a", False, []),
    (True, True, "a", False, []),
    (True, False, "other", False, []),
    (False, False, "a", True, ["open", "close"]),
    (False, True, "a", True, []),
])
def test_reader_link_and_discard_semantics(linked, discarded, session, slow, want):
    ceilings = SLOW_REVIEW if slow else FAST_REVIEW

    def event(kind, ident, **data):
        return SimpleNamespace(kind=kind, event_id=ident, task="task", run="run", data=data)

    events = [event("budget_snapshot", ident, scope="review", meter_id="meter", session_id="a",
                    max_seconds=ceilings.seconds, max_requests=ceilings.requests, max_runs=ceilings.runs,
                    requests=0, runs=0, seconds=0, complete=True)
              for ident in ("open", "close")]
    if linked:
        events.append(event("review_invoked", "link", budget_event="open", session_id=session))
    notes = [event("annotation", "note-" + ident, note="DISCARDED", target=ident)
             for ident in ("open", "close")] if discarded else []
    held = SimpleNamespace(events=lambda **kw: events, annotations=lambda task: notes)
    effective, status = session_frame.effective_review_meters(held, "task", "run")
    assert status is None and [e.event_id for e in effective] == want


def reader_sites(source):
    """Inventory access to raw snapshot identities or labels, even in a new module."""
    tree = ast.parse(source)
    markers = {"budget_snapshot", "meter_id", "max_requests", "DISCARDED", "PROVISIONAL"}
    sites = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(isinstance(child, ast.Constant) and child.value in markers
                   for child in ast.walk(node) if isinstance(child, ast.Constant) and isinstance(child.value, str)):
                sites.add(node.name)
    return sites


@pytest.mark.parametrize("body", [
    "return sum(e.kind == 'budget_snapshot' for e in held.events())",
    "return [e for e in snapshots if e.data['meter_id']]",
    "return [e for e in snapshots if e.data['max_requests'] == 2]",
    "return [e for e in labels if e.data.get('note') == 'DISCARDED']",
])
def test_inventory_detects_raw_and_label_only_readers(body):
    assert reader_sites("def bypass(held, snapshots, labels):\n    " + body) == {"bypass"}


def test_review_meter_reader_inventory():
    # These are producers/schema declarations or the existing session-only reducer;
    # none interprets a review meter as effective. All other access needs review.
    allowed = {
        "src/g6/harness/session_frame.py": {"effective_review_meters", "__init__", "_discard_opening"},
        "src/g6/harness/shared_budget.py": {"meter_id", "snapshot"},
        "src/g6/harness/self_view.py": {"_reduce", "_budget"},
        "src/g6/harness/workflow/typed_writer.py": {"_limit", "append_typed"},
        "src/g6/harness/workflow/typed_schema.py": {"envelope_missing"},
    }
    # Audited exemptions cannot silently grow a review-counting branch. A source
    # change in one requires reviewing the exemption, including its scope guard.
    audited = {
        # LEAD NOTE 2026-12-11 (w2bp2fu3 r3): re-audited. F2 changed Review.__init__: a directly built
        # Review takes its baseline from durable history (an explicitly supplied Frame baseline is kept).
        # LEAD NOTE 2026-12-11 (w2b-p2-fu4 r1): N1 changed Review.__init__; pin its re-audited AST digest.
        ("src/g6/harness/session_frame.py", "__init__"):
            # LEAD NOTE: re-audited after fu4 repair 2 (opening baseline moved to __new__)
            # LEAD NOTE 12-17: re-audited, only the ruled stop/containment re-raises changed
            "4abeac7c00b7611c983c1d07ccf3d41068e153713813ab6fd738336f5a38ea11",
        ("src/g6/harness/session_frame.py", "_discard_opening"):
            "ace3cbc2fdbd4a861a558544c0862ae6ad495b79b4c2eeb145d3dbf18217fc2a",
        ("src/g6/harness/self_view.py", "_budget"):
            "4c3c12e1116c0a448b34c471bf638956fa0acc1dc19bca49edcab5bf6b2b0b8c",
        # LEAD NOTE 2026-12-11 (w2b-p2-fu4 r1): L4 changed _reduce to read effective review meters; pin its AST digest.
        ("src/g6/harness/self_view.py", "_reduce"):
            "269c2cc5adb9a184edcc717342efa0486f378537e25209b6ecb48baa31ae583f",
        ("src/g6/harness/workflow/typed_writer.py", "_limit"):
            "9d89b9c5a27a5df292cd86cf09fc1d892cde8b7d76e03cb1ccb15668ad1c1a72",
        ("src/g6/harness/workflow/typed_writer.py", "append_typed"):
            # Group E merge audit: recovers candidate_approval positions before
            # accounting, then retains the existing budget_snapshot producer
            # and storage limits. It adds no effective-review meter reader.
            "d1ab79e4137d52154e05c3b13789a81b9dc90bfe77162fa38ca9d59d473784e7",
        ("src/g6/harness/workflow/typed_schema.py", "envelope_missing"):
            "55f342598a2f66bbe5179a9abb3ab08912b094e53f8ef897d463ee704b1d5f82",
        ("src/g6/harness/shared_budget.py", "meter_id"):
            "6c6b3117379a52b41f58eb84f6fa79e2f0086eda9bebf348a3a8819f86316ded",
        ("src/g6/harness/shared_budget.py", "snapshot"):
            "449ce0ce034497ec7aa417e71458f220b440613fcf22d6a0af27368b5ac78bf4",
    }
    paths = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "--", "src"], text=True).splitlines()
    unexpected = {}
    for path in paths:
        if not path.endswith(".py"):
            continue
        source = Path(path).read_text(encoding="utf-8-sig")
        sites = reader_sites(source)
        for node in ast.walk(ast.parse(source)):
            expected = audited.get((path, getattr(node, "name", None)))
            if expected is not None and isinstance(node, ast.FunctionDef) and reader_sites(ast.unparse(node)):
                actual = hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()
                assert actual == expected, "Re-audit raw meter exemption: " + path + "::" + node.name
        extra = sites - allowed.get(path, set())
        if extra:
            unexpected[path] = sorted(extra)
    assert not unexpected, "raw snapshot/label reader bypasses effective_review_meters: " + json.dumps(unexpected)
    assert callable(getattr(session_frame, "effective_review_meters", None))
