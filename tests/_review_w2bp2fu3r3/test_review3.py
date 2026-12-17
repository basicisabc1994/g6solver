"""fu3 review 3: independent probes of repair 3 (F1 link binding, F2 durable baseline, F3 unreadable rows).

Production is the archived revision named to run_review.py. Persistence is the real ProjectRecord
and typed writer (disk fixture); evaluation and calibration are the inherited scripted rig.
Restart reads use a fresh Python process. No forged reader, count or ledger byte unless a test says so.
"""
from contextlib import nullcontext
from dataclasses import replace
import inspect
import json
import os
import subprocess
import sys
import time

import pytest

from g6.harness import control, session_frame, trained_route
from g6.harness.shared_budget import FAST_REVIEW
from g6.harness.workflow import record, typed_writer
from g6.mcp import review_reply
from tests._review_w2bp2r4.test_adversarial import CELL, rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401

UNREADABLE = "G6_E_WORKFLOW_RECORD_UNREADABLE"


def reader():
    held = getattr(session_frame, "effective_review_meters", None)
    if held is None:
        pytest.skip("effective_review_meters does not exist at this revision")
    return held


def fast(events):
    return [e for e in events if e.kind == "budget_snapshot" and e.data.get("scope") == "review"
            and e.data.get("max_requests") == FAST_REVIEW.requests]


def read(disk):
    boundary = disk.frame.boundary
    return reader()(record.ProjectRecord(disk.held.project), boundary.task, boundary.run)


def restart_read(disk):
    reader()
    boundary = disk.frame.boundary
    script = (
        "import json,sys; from g6.harness.session_frame import effective_review_meters; "
        "from g6.harness.workflow.record import ProjectRecord; "
        "events,status=effective_review_meters(ProjectRecord(sys.argv[1]),sys.argv[2],sys.argv[3]); "
        "print(json.dumps([[e.event_id for e in events],status]))")
    result = subprocess.run([sys.executable, "-B", "-c", script, disk.held.project, boundary.task, boundary.run],
                            env=dict(os.environ), capture_output=True, text=True, check=True, timeout=60)
    ids, status = json.loads(result.stdout)
    return set(ids), status


def review_here(disk, door):
    """One review in the CURRENT frame context (no new entry)."""
    root = disk.host.root
    if door == "python":
        with control.reviewing("stop", root, "HEAD", "Review routing"):
            return disk.host.evaluate(root)
    return review_reply.review(root, base="HEAD", task="Review routing", requirements=[])


def links(disk):
    return [e for e in disk.events() if e.kind == "review_invoked"]


# --- (a) healthy fast reviews must not read void (no false slow) --------------------------------------------------

@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("shape", ["sequential-same-entry", "entry-less", "entry-less-twice",
                                   "nested-other-entry", "direct-sequential"])
def test_healthy_fast_reviews_stay_effective_after_restart(disk, monkeypatch, door, shape):
    reader()
    disk.host.mount("fast")
    frame = disk.frame
    if shape == "direct-sequential":
        monkeypatch.setattr(session_frame.Frame, "open_review", lambda self, trigger, checkpoint, **kw:
                            session_frame.Review(self.boundary, trigger, checkpoint, **kw))
    with session_frame.use(frame):
        if shape in ("sequential-same-entry", "direct-sequential"):
            with frame.entry("tool_review_patch", "d" * 64, "e" * 64):
                review_here(disk, door)
                review_here(disk, door)
            expected = 2
        elif shape == "entry-less":
            review_here(disk, door)
            expected = 1
        elif shape == "entry-less-twice":
            review_here(disk, door)
            review_here(disk, "mcp" if door == "python" else "python")
            expected = 2
        else:
            with frame.entry("tool_review_patch", "d" * 64, "e" * 64):
                with control.reviewing("stop", disk.host.root, "HEAD", "Review routing"):
                    with frame.entry("tool_review_patch", "1" * 64, "2" * 64):
                        if door == "python":
                            with control.reviewing("stop", disk.host.root, "HEAD", "Review routing"):
                                disk.host.evaluate(disk.host.root)
                        else:
                            review_reply.review(disk.host.root, base="HEAD", task="Review routing", requirements=[])
                    disk.host.evaluate(disk.host.root)
            expected = 2
    scopes = [s for s in disk.host.observations if s is not None]
    assert len({id(s) for s in scopes}) == expected
    assert all(s.mode == "fast" and s.invoked is not None for s in scopes), [(s.mode, s.route) for s in scopes]
    assert len(links(disk)) == expected
    raw_fast = {e.event_id for e in fast(disk.events())}
    assert len(raw_fast) == 2 * expected
    effective, status = restart_read(disk)
    assert status is None
    assert raw_fast <= effective, ("a healthy linked fast review reads void after restart", shape,
                                   sorted(raw_fast - effective))


# --- (a) F1: links an honest-but-crashed or concurrent writer can leave -------------------------------------------

def _stop_before_link(disk, monkeypatch, door):
    append = disk.held.append

    def stop(event):
        if event.kind == "review_invoked":
            raise KeyboardInterrupt("stopped before its own link")
        return append(event)

    monkeypatch.setattr(disk.held, "append", stop)
    with pytest.raises(KeyboardInterrupt):
        disk.invoke(door)
    monkeypatch.setattr(disk.held, "append", append)


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("variant", ["own-mode-other-invocation", "own-mode-other-session",
                                     "own-mode-other-phase", "own-mode-closing-anchor-other-invocation"])
def test_misattributed_link_to_own_mode_cannot_commit_void_meter(disk, monkeypatch, door, variant):
    reader()
    disk.host.mount("fast")
    before = {e.event_id for e in disk.events()}
    _stop_before_link(disk, monkeypatch, door)
    new = [e for e in disk.events() if e.event_id not in before]
    void = fast(new)
    mode, = [e for e in new if e.kind == "mode_selected"]
    assert void and mode.data["mode"] == "fast" and not [e for e in new if e.kind == "review_invoked"]
    # A later, complete review under another entry supplies a real other invocation.
    disk.invoke(door)
    other, = links(disk)
    anchor = void[-1] if "closing" in variant else void[0]
    assert other.data["invocation_id"] != anchor.data["invocation_id"]
    session, phase, invocation = anchor.data["session_id"], anchor.data["phase"], anchor.data["invocation_id"]
    if "other-invocation" in variant:
        invocation = other.data["invocation_id"]
    elif variant == "own-mode-other-session":
        session = "9" * 64
    elif variant == "own-mode-other-phase":
        phase = "sentinel" if phase != "sentinel" else "repair"
    payload = dict(checkpoint_sha256=other.data["checkpoint_sha256"], trigger=other.data["trigger"],
                   budget_event=anchor.event_id, mode_event=mode.event_id)
    result = REAL_APPEND(disk.held, anchor.task, anchor.run, "review_invoked", session_id=session,
                         phase=phase, invocation_id=invocation, data=payload)
    assert result.status == "written", result
    effective, status = restart_read(disk)
    assert status is None
    assert not effective & {e.event_id for e in void}, (variant, "a misattributed link committed a void fast meter")
    assert {e.event_id for e in fast(disk.events()) if e.event_id not in before
            and e.event_id not in {v.event_id for v in void}} <= effective


# --- (b) F2: durable opening baseline ---------------------------------------------------------------------------

def _inject_inside_constructor_read(disk, monkeypatch, *, mode="fast"):
    """Append one same-invocation decision with the production writer, inside Review.__init__'s own history read,
    before that read reaches the chain (the fu3 review 1 probe, applied to the direct constructor)."""
    injected = []
    real_events = disk.held.events

    def events(**filters):
        inside = any(f.function == "__init__" and isinstance(f.frame.f_locals.get("self"), session_frame.Review)
                     for f in inspect.stack())
        if inside and not injected:
            boundary = session_frame.current().boundary
            data = dict(mode=mode, router_kind="cold_rule", risk="medium", novelty="seen",
                        competence_event="f" * 64, choice_reason="fallback")
            result = REAL_APPEND(boundary.record, boundary.task, boundary.run, "mode_selected",
                                 session_id=boundary.session_id, phase=boundary.phase,
                                 invocation_id=boundary.invocation_id, data=data)
            assert result.status == "written"
            injected.append(result.event_id)
        return real_events(**filters)

    monkeypatch.setattr(disk.held, "events", events)
    return injected


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("trained", [True, False], ids=["trained", "cold"])
def test_direct_constructor_window_includes_decision_during_its_opening_read(disk, monkeypatch, door, trained):
    if trained:
        disk.host.mount("fast")
    else:
        monkeypatch.setattr(trained_route, "source", lambda: None)
    monkeypatch.setattr(session_frame.Frame, "open_review", lambda self, trigger, checkpoint, **kw:
                        session_frame.Review(self.boundary, trigger, checkpoint, **kw))
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        injected = _inject_inside_constructor_read(disk, monkeypatch)
        reply = review_here(disk, door)
    decisions = [e for e in disk.events() if e.kind == "mode_selected"]
    assert len(decisions) == 2 and injected == [decisions[0].event_id]
    assert len({e.data["invocation_id"] for e in decisions}) == 1
    assert not links(disk), ("direct Review treated a same-invocation decision appended during its own "
                             "construction as past history", route(reply))
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_characterize_frame_door_opening_boundary_is_its_pre_read(disk, monkeypatch, door):
    """Characterization (expected to PASS at head and base): at the Frame door a same-invocation decision
    appended during Frame.open_review's own pre-read is also treated as past history. The opening boundary
    of the window is the history read at both doors; only its position relative to __init__ differs."""
    disk.host.mount("fast")
    injected = []
    real_events = disk.held.events

    def events(**filters):
        names = [f.function for f in inspect.stack()]
        if "open_review" in names and "__init__" not in names and not injected:
            boundary = session_frame.current().boundary
            result = REAL_APPEND(boundary.record, boundary.task, boundary.run, "mode_selected",
                                 session_id=boundary.session_id, phase=boundary.phase,
                                 invocation_id=boundary.invocation_id,
                                 data=dict(mode="fast", router_kind="cold_rule", risk="medium", novelty="seen",
                                           competence_event="f" * 64, choice_reason="fallback"))
            assert result.status == "written"
            injected.append(result.event_id)
        return real_events(**filters)

    monkeypatch.setattr(disk.held, "events", events)
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        review_here(disk, door)
    assert injected and len(links(disk)) == 1


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("shape", ["sequential-same-entry", "entry-less"])
def test_healthy_cold_fast_reviews_stay_effective_after_restart(disk, monkeypatch, door, shape):
    reader()
    monkeypatch.setattr(trained_route, "source", lambda: None)
    with session_frame.use(disk.frame), (disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64)
                                         if shape != "entry-less" else nullcontext()):
        review_here(disk, door)
        review_here(disk, door)
    scopes = {id(s): s for s in disk.host.observations}.values()
    assert len(scopes) == 2 and all(s.mode == "fast" and s.invoked is not None for s in scopes)
    raw_fast = {e.event_id for e in fast(disk.events())}
    effective, status = restart_read(disk)
    assert status is None and len(raw_fast) == 4 and raw_fast <= effective


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_direct_constructor_with_unreadable_history_is_slow(disk, monkeypatch, door):
    disk.host.mount("fast")
    monkeypatch.setattr(session_frame.Frame, "open_review", lambda self, trigger, checkpoint, **kw:
                        session_frame.Review(self.boundary, trigger, checkpoint, **kw))
    real_events = disk.held.events
    failed = []

    def events(**filters):
        inside = any(f.function == "__init__" and isinstance(f.frame.f_locals.get("self"), session_frame.Review)
                     for f in inspect.stack())
        if inside and not failed:
            failed.append(True)
            raise OSError("history unreadable at construction")
        return real_events(**filters)

    monkeypatch.setattr(disk.held, "events", events)
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        reply = review_here(disk, door)
    monkeypatch.setattr(disk.held, "events", real_events)
    scope = disk.host.observations[-1]
    assert failed and scope.mode == "slow" and scope.mode_result is None and scope.invoked is None
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    effective, status = read(disk)
    assert status is None and not fast(effective)


# --- (c) F3: unusable legacy keys, truncated chains, doors ------------------------------------------------------

LEGACY = [("mode_selected", "invocation_id"), ("mode_selected", "session_id"), ("mode_selected", "phase"),
          ("budget_snapshot", "session_id"), ("review_invoked", "mode_event")]


def _legacy_copy(original, **changes):
    """A storage-readable legacy row (no w_version), as fu3 review 2's F3 probe builds it."""
    payload = {k: v for k, v in original.data.items() if k != "w_version"}
    payload.update(changes)
    return replace(original, event_id="f" * 64, data=payload, missing=())


@pytest.mark.parametrize("kind,field", LEGACY, ids=["-".join(p) for p in LEGACY])
@pytest.mark.parametrize("door", ["python", "mcp"])
def test_legacy_list_key_is_unreadable_and_doors_keep_shape(disk, door, kind, field):
    reader()
    disk.host.mount("fast")
    clean = disk.invoke(door)
    original = next(e for e in disk.events() if e.kind == kind)
    assert disk.held.append(_legacy_copy(original, **{field: []}))
    assert read(disk) == ((), UNREADABLE)
    # A later review at the same door: no TypeError, the reply keeps its keys, no fast count appears.
    after = disk.invoke(door)
    assert set(after) == set(clean) and set(after["assessment"]) == set(clean["assessment"])
    assert route(after) == route(clean)
    assert restart_read(disk) == (set(), UNREADABLE)


COUNTERS = [("fast", "requests"), ("fast", "max_requests"), ("fast", "seconds"), ("fast", "max_runs"),
            ("slow", "requests"), ("slow", "seconds")]


@pytest.mark.parametrize("meter,field", COUNTERS, ids=["-".join(p) for p in COUNTERS])
def test_legacy_list_meter_value_is_never_an_effective_reading(disk, meter, field):
    """F3 ruling: legacy list rows give an unreadable status and never count. A copied legacy row of a real
    meter whose counter or ceiling is a list must not be returned as a readable effective meter reading."""
    reader()
    disk.host.mount(meter)
    disk.invoke("mcp")
    original = [e for e in disk.events() if e.kind == "budget_snapshot" and e.data.get("scope") == "review"][0]
    legacy = _legacy_copy(original, **{field: []})
    assert disk.held.append(legacy)
    record.ProjectRecord(disk.held.project).events(task=original.task, run=original.run)  # storage-readable
    effective, status = read(disk)
    returned = [e for e in effective if e.event_id == legacy.event_id]
    assert status == UNREADABLE or not returned, (
        "a legacy list-valued meter row is returned as a readable effective meter", field, status,
        returned and returned[0].data.get(field))


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_truncated_run_chain_reads_unreadable_and_review_is_slow(disk, door):
    reader()
    disk.host.mount("fast")
    clean = disk.invoke(door)
    chain = disk.held.run_chain(disk.frame.boundary.task, disk.frame.boundary.run).path
    with chain.open("ab") as out:
        out.write(b'{"body": {"kind": "review_invo')  # a crash mid-append
    assert read(disk) == ((), UNREADABLE)
    after = disk.invoke(door)
    assert after.get("ok") is clean.get("ok") is True and "assessment" in after
    assert route(after) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    assert restart_read(disk) == (set(), UNREADABLE)


# --- (d) consumers: the self-view's route report for a review that ran slow ----------------------------------------

@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("failure", ["provisional-refused", "late-discard"])
def test_self_view_does_not_report_fast_for_a_review_that_ran_slow(disk, monkeypatch, door, failure):
    from g6.harness import self_view

    disk.host.mount("fast")
    if failure == "provisional-refused":
        monkeypatch.setattr(disk.held, "annotate", lambda event: False)
    else:
        decisions, injected = [], []

        def writes(*args, **kwargs):
            result = REAL_APPEND(*args, **kwargs)
            if args[3] == "mode_selected":
                decisions.append((args, kwargs))
            if args[3] == "budget_snapshot" and not injected:
                injected.append(REAL_APPEND(*decisions[0][0], **decisions[0][1]).event_id)
            return result

        monkeypatch.setattr(typed_writer, "append_typed", writes)
    reply = disk.invoke(door)
    monkeypatch.setattr(typed_writer, "append_typed", REAL_APPEND)
    scope = disk.host.observations[-1]
    assert scope.mode == "slow" and scope.invoked is None
    assert route(reply) == dict(router="cold_rule", mode="slow", reason="not_recorded")
    effective, status = read(disk)
    assert status is None and not fast(effective)
    with session_frame.use(disk.frame):
        view = self_view.self_view(control.session_events(disk.frame), clock=time.monotonic)
    assert view.mode != "fast", "the self-view reports a fast route for a review whose fast meter is void"


# --- (e) the lead note: the re-audited __init__ digest is the source under test ----------------------------------

def test_reaudited_init_digest_matches_this_revision():
    import ast
    import hashlib
    from pathlib import Path

    reader()
    source = Path(session_frame.__file__).read_text(encoding="utf-8-sig")
    found = [hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()
             for node in ast.walk(ast.parse(source))
             if isinstance(node, ast.FunctionDef) and node.name == "__init__"
             and "_NO_OPENING_BASELINE" in ast.unparse(node)]
    # LEAD NOTE 2026-12-11 (w2b-p2-fu4 r1): N1 changed Review.__init__; pin its re-audited AST digest.
    # LEAD NOTE: re-audited after fu4 repair 2 (opening baseline moved to __new__)
    # LEAD NOTE 12-17: re-audited, only the ruled stop/containment re-raises changed
    assert found == ["4abeac7c00b7611c983c1d07ccf3d41068e153713813ab6fd738336f5a38ea11"]
