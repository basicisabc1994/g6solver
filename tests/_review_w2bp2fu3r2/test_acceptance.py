"""Controls for interrupted write order, pure readings, and meter boundaries."""
from dataclasses import replace
import asyncio

import pytest

from g6.core.ledger import digest
from g6.harness import session_frame
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import record, typed_writer
from tests._review_w2bp2r4.test_adversarial import rig  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401
from tests._review_w2bp2fu3r2.test_adversarial import reader, read, fast, restart_read


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("stage", ["provisional-before", "provisional-after", "snapshot-after", "link-before", "discard"])
@pytest.mark.parametrize("stop", [SystemExit, asyncio.CancelledError], ids=["exit", "cancel"])
def test_stop_before_valid_link_leaves_no_effective_fast_meter(disk, monkeypatch, door, stage, stop):
    reader()
    disk.host.mount("fast")
    annotate, append = disk.held.annotate, disk.held.append
    stopped = stop("stop at write-order seam")
    snapshots, decisions = [], []

    def labels(event):
        if event.data["note"] == "PROVISIONAL":
            if stage == "provisional-before":
                raise stopped
            result = annotate(event)
            if stage == "provisional-after":
                raise stopped
            return result
        if stage == "discard":
            raise stopped
        return annotate(event)

    def writes(event):
        if event.kind == "review_invoked" and stage == "link-before":
            raise stopped
        result = append(event)
        if event.kind == "budget_snapshot":
            snapshots.append(event.event_id)
            if stage == "snapshot-after":
                raise stopped
        return result

    def typed(*args, **kwargs):
        result = REAL_APPEND(*args, **kwargs)
        if args[3] == "mode_selected":
            decisions.append((args, kwargs))
        if args[3] == "budget_snapshot" and stage == "discard" and len(snapshots) == 1:
            REAL_APPEND(*decisions[0][0], **decisions[0][1])
        return result

    monkeypatch.setattr(disk.held, "annotate", labels)
    monkeypatch.setattr(disk.held, "append", writes)
    monkeypatch.setattr(typed_writer, "append_typed", typed)
    with pytest.raises(stop) as raised:
        disk.invoke(door)
    assert raised.value is stopped
    assert session_frame._REVIEW.get() is None
    assert not [e for e in disk.events() if e.kind == "review_invoked"]
    effective, status = read(disk, fresh=True)
    assert status is None and not fast(effective)
    ids, status = restart_read(disk)
    assert status is None and not set(ids) & {e.event_id for e in fast(disk.events())}


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("scope", ["session", "improvement", "prompt"])
def test_reader_does_not_accept_nonreview_snapshot(disk, door, scope):
    reader()
    disk.host.mount("fast")
    disk.invoke(door)
    original = fast(disk.events())[0]
    payload = {k: v for k, v in original.data.items()
               if k not in ("w_version", "seq", "session_id", "phase", "invocation_id")}
    payload["scope"] = scope
    result = REAL_APPEND(disk.held, original.task, original.run, "budget_snapshot", data=payload,
        session_id=original.data["session_id"], phase=original.data["phase"],
        invocation_id=original.data["invocation_id"])
    assert result.status == "written"
    effective, status = read(disk)
    assert status is None and result.event_id not in {e.event_id for e in effective}


@pytest.mark.parametrize("mode", ["fast", "slow"])
def test_reader_is_pure_and_discard_overrides_valid_link(disk, monkeypatch, mode):
    reader()
    disk.host.mount(mode)
    disk.invoke("mcp")
    original = next(e for e in disk.events() if e.kind == "budget_snapshot")
    data = dict(target=original.event_id, note="DISCARDED", by="g6.review")
    label = record.Event(project=disk.held.project, task=original.task, run=original.run,
        event_id=record.event_id(original.run, "annotation", digest(data)), kind="annotation",
        at=record.now(), provenance="attributed_label", sources=original.sources,
        baseline_sha256="", artifact_sha256="", data=data)
    assert disk.held.annotate(label)
    before = (disk.events(), disk.held.annotations(original.task))

    def no_write(*args, **kwargs):
        pytest.fail("effective reading attempted a write")

    monkeypatch.setattr(disk.held, "append", no_write)
    monkeypatch.setattr(disk.held, "annotate", no_write)
    for _ in range(2):
        effective, status = read(disk)
        assert status is None and original.event_id not in {e.event_id for e in effective}
    assert before == (disk.events(), disk.held.annotations(original.task))


@pytest.mark.parametrize("dimension", ["task", "run", "session_id", "meter_id"])
def test_other_key_cannot_inherit_healthy_fast_meter(disk, dimension):
    reader()
    disk.host.mount("fast")
    disk.invoke("mcp")
    anchor = fast(disk.events())[0]
    data = {**anchor.data}
    changes = dict(event_id="f" * 64)
    if dimension in ("task", "run"):
        changes[dimension] = "f" * (32 if dimension == "run" else 64)
    else:
        data[dimension] = "f" * 64
    other = replace(anchor, data=data, **changes)
    assert disk.held.append(other) if dimension not in ("task", "run") else True
    # The real reader filters keys even if a source's filtering is conservative.
    class ChainView:
        def events(self, **kwargs):
            return (*disk.events(), other)

        def annotations(self, task):
            return disk.held.annotations(task)

    effective, status = reader()(ChainView(), anchor.task, anchor.run)
    assert status is None and other.event_id not in {e.event_id for e in effective}
