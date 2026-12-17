"""fu4 review 2: reviewer-written tests (run via run_review.py --rev REV)."""
import ast
import copy
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tarfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.harness import session_frame
from g6.harness.shared_budget import FAST_REVIEW, SLOW_REVIEW
from g6.harness.workflow import record, typed_schema
from tests._review_w2bp2r4.test_adversarial import rig, route  # noqa: F401
from tests._review_w2bp2fu4.test_adversarial import disk, REAL_APPEND  # noqa: F401
from tests._review_w2bp2fu4r1.test_review import in_entry, readings

UNREADABLE = "G6_E_WORKFLOW_RECORD_UNREADABLE"
MISSING = object()
HERE = Path(__file__).resolve().parent
V040, BASE, REPAIR2, LN, DOC = "b4e363eb", "c7e497ec", "9c9c7429", "a71a8204", "3717fa0f"
OLD_INIT = "7d8d1fb641bbc7a657dfaeae7ec91fa77ea27b295e1ec5899f56f03ee8b3de4c"
# LEAD NOTE 12-17: re-audited, only the ruled stop/containment re-raises changed
NEW_INIT = "4abeac7c00b7611c983c1d07ccf3d41068e153713813ab6fd738336f5a38ea11"
REVIEWED_INIT = "f93d485a4bd0249b2d77862b14735b5c21c03c4e583e3d1aa3a3022b8f468ee2"  # LEAD NOTE 12-17: the reviewed lane revisions keep their digest; NEW_INIT is the loaded tree after the ruled re-raises


@pytest.fixture(autouse=True)
def isolated_homes(tmp_path, monkeypatch):
    for name in ("G6_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME"):
        home = tmp_path / name.lower()
        home.mkdir()
        monkeypatch.setenv(name, str(home))


def git(*args, binary=False):
    root = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--show-toplevel"], check=True,
                          stdout=subprocess.PIPE, text=True).stdout.strip()
    out = subprocess.run(["git", "-C", root, *args], check=True, stdout=subprocess.PIPE).stdout
    return out if binary else out.decode("utf-8")


def direct_reviews(monkeypatch):
    """Route the product entry through a directly built Review (the public constructor)."""
    monkeypatch.setattr(session_frame.Frame, "open_review", lambda self, trigger, checkpoint, **kw:
                        session_frame.Review(self.boundary, trigger, checkpoint, **kw))


# --- (b) the meter rule over malformed shapes, on the reader alone -------------------------------------------------

def synthetic(mutate):
    data = dict(scope="review", meter_id="a" * 64, session_id="b" * 64, phase="repair",
                max_seconds=SLOW_REVIEW.seconds, max_requests=SLOW_REVIEW.requests, max_runs=SLOW_REVIEW.runs,
                requests=0, runs=0, seconds=0.0, complete=True)
    mutate(data)
    event = SimpleNamespace(kind="budget_snapshot", event_id="snap", task="task", run="run", data=data)
    held = SimpleNamespace(events=lambda **kw: [event], annotations=lambda task: [])
    effective, status = session_frame.effective_review_meters(held, "task", "run")
    return [e.event_id for e in effective], status


def setter(field, value):
    def mutate(data):
        if value is MISSING:
            data.pop(field)
        else:
            data[field] = value
    return mutate


BAD = {
    # Ruled: missing requests or max_seconds, or a non-bool complete.
    "missing-requests": ("requests", MISSING), "missing-max_seconds": ("max_seconds", MISSING),
    "complete-None": ("complete", None), "complete-int1": ("complete", 1), "complete-int0": ("complete", 0),
    "complete-float": ("complete", 1.0), "complete-str": ("complete", "true"), "complete-list": ("complete", [True]),
    "complete-dict": ("complete", {"v": True}), "complete-missing": ("complete", MISSING),
    # Typed counters and ceilings (documented: invalid types or negative values are unreadable).
    "requests-True": ("requests", True), "requests-False": ("requests", False), "requests-neg": ("requests", -1),
    "requests-float": ("requests", 0.0), "requests-str": ("requests", "0"), "requests-None": ("requests", None),
    "requests-list": ("requests", [0]), "requests-dict": ("requests", {"n": 0}),
    "requests-huge": ("requests", typed_schema.MAX_U + 1),
    "max_seconds-nan": ("max_seconds", float("nan")), "max_seconds-inf": ("max_seconds", float("inf")),
    "max_seconds-ninf": ("max_seconds", float("-inf")), "max_seconds-negzero": ("max_seconds", -0.0),
    "max_seconds-neg": ("max_seconds", -1), "max_seconds-True": ("max_seconds", True),
    "max_seconds-str": ("max_seconds", "300"), "max_seconds-None": ("max_seconds", None),
    "max_seconds-list": ("max_seconds", [300]), "max_seconds-big": ("max_seconds", 1e300),
    "seconds-nan": ("seconds", float("nan")), "seconds-inf": ("seconds", float("inf")), "seconds-neg": ("seconds", -0.5),
    "runs-True": ("runs", True), "max_runs-True": ("max_runs", True), "max_requests-neg": ("max_requests", -10),
    "input_tokens-True": ("input_tokens", True), "max_output_tokens-neg": ("max_output_tokens", -1),
    "meter_id-list": ("meter_id", ["a"]), "meter_id-dict": ("meter_id", {"a": 1}),
}


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_b_every_malformed_shape_is_unreadable_never_effective_never_a_crash(case):
    field, value = BAD[case]
    assert synthetic(setter(field, value)) == ([], UNREADABLE)


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_b_extra_keys_do_not_rescue_a_malformed_row(case):
    field, value = BAD[case]

    def mutate(data):
        setter(field, value)(data)
        data.update(extra="x", nested={"requests": 0, "complete": True})
    assert synthetic(mutate) == ([], UNREADABLE)


@pytest.mark.parametrize("mutate", [
    setter("complete", False), setter("seconds", 0), setter("max_seconds", 300.0),
    lambda data: data.update(extra=1, nested={"k": [1]}), lambda data: data.update(input_tokens=5)],
    ids=["complete-False", "seconds-int", "max_seconds-float", "extra-keys", "tokens"])
def test_b_well_formed_slow_meter_stays_effective(mutate):
    assert synthetic(mutate) == (["snap"], None)


# --- (b) the same rule on a real record (forged rows that the record actually stores) ------------------------------

def forge(disk, mutate):
    disk.host.mount("fast")
    disk.invoke("mcp")
    original = next(event for event in disk.events()
                    if event.kind == "budget_snapshot" and event.data.get("scope") == "review")
    payload = {key: v for key, v in original.data.items() if key != "w_version"}
    mutate(payload)
    try:
        stored = disk.held.append(replace(original, event_id="f" * 64, data=payload, missing=()))
    except record.EventRefused:
        stored = False
    effective, status = readings(disk)
    return stored, [event.event_id for event in effective], status


@pytest.mark.parametrize("field,value", [
    ("complete", 1), ("complete", 0), ("complete", None), ("requests", 2 ** 64), ("max_seconds", float("nan")),
    ("max_seconds", float("inf"))],
    ids=["complete-int1", "complete-int0", "complete-null", "requests-2**64", "max_seconds-nan", "max_seconds-inf"])
def test_b_stored_malformed_committed_meter_row_is_unreadable(disk, field, value):
    stored, ids, status = forge(disk, setter(field, value))
    if not stored:
        pytest.skip("the record refuses to store this shape")
    assert (ids, status) == ([], UNREADABLE), ("forged row read as effective" if "f" * 64 in ids else ids, field)


def test_b_stored_well_formed_complete_false_snapshot_stays_effective(disk):
    stored, ids, status = forge(disk, setter("complete", False))
    assert stored and status is None and "f" * 64 in ids


# LIMIT (L1): the other registry-required counters and ceilings. The ruling names only requests and max_seconds.
@pytest.mark.parametrize("field", [
    pytest.param("runs", marks=pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit L1-missing-runs; 0.5.0 known limit")),
    pytest.param("seconds", marks=pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit L1-missing-seconds; 0.5.0 known limit")),
    pytest.param("max_requests", marks=pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit L1-missing-max_requests; 0.5.0 known limit")),
    pytest.param("max_runs", marks=pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit L1-missing-max_runs; 0.5.0 known limit")),
    "meter_id",
])
def test_b_limit_other_required_meter_fields_missing_is_not_effective(disk, field):
    stored, ids, status = forge(disk, setter(field, MISSING))
    assert stored
    assert "f" * 64 not in ids, ("row missing a registry-required field read as effective", field)


# --- (a) F1 at every entry point ------------------------------------------------------------------------------------

@pytest.mark.parametrize("door", ["python", "mcp"])
def test_a_two_earlier_unlinked_own_decisions_do_not_void_the_third_review(disk, monkeypatch, door):
    disk.host.mount("fast")
    direct_reviews(monkeypatch)
    real_annotate = disk.held.annotate
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        monkeypatch.setattr(disk.held, "annotate", lambda event: False)
        first, second = in_entry(disk, door), in_entry(disk, door)
        monkeypatch.setattr(disk.held, "annotate", real_annotate)
        third = in_entry(disk, door)
    assert (route(first)["mode"], route(second)["mode"], route(third)["mode"]) == ("slow", "slow", "fast")
    assert [e.kind for e in disk.events()].count("review_invoked") == 1


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_a_decision_appended_during_initialization_still_voids_the_review(disk, monkeypatch, door):
    """The baseline must not be taken late: a second own decision after __new__ stays in-window."""
    disk.host.mount("fast")
    direct_reviews(monkeypatch)
    real_control = session_frame._control

    def twice(boundary, cell_inputs):
        real_control(boundary, cell_inputs)
        return real_control(boundary, cell_inputs)
    monkeypatch.setattr(session_frame, "_control", twice)
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        reply = in_entry(disk, door)
    assert route(reply)["mode"] == "slow"
    assert "review_invoked" not in [e.kind for e in disk.events()]


def build(disk, cls=session_frame.Review):
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        return cls(disk.frame.boundary, "stop", "d" * 64)


class Sneaky(session_frame.Review):
    """A subclass whose __new__ never runs Review.__new__ (no opening baseline)."""

    def __new__(cls, *args, **kwargs):
        return object.__new__(cls)


def bare(boundary, trigger, checkpoint, **kw):
    """An alternate constructor: allocate without __new__, then run __init__."""
    review = object.__new__(session_frame.Review)
    session_frame.Review.__init__(review, boundary, trigger, checkpoint, **kw)
    return review


@pytest.mark.parametrize("door", ["python", "mcp"])
@pytest.mark.parametrize("maker", ["plain", "subclass", "bare", "none_baseline"])
def test_a_constructors_without_a_baseline_fail_closed(disk, monkeypatch, maker, door):
    """Control: the plain direct Review opens fast on this path; every baseline-free route fails closed."""
    disk.host.mount("fast")
    make = dict(plain=session_frame.Review, subclass=Sneaky, bare=bare,
                none_baseline=lambda *a, **kw: session_frame.Review(*a, **kw, _opened=None))[maker]
    monkeypatch.setattr(session_frame.Frame, "open_review", lambda self, trigger, checkpoint, **kw:
                        make(self.boundary, trigger, checkpoint, **kw))
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        reply = in_entry(disk, door)
    linked = [e.kind for e in disk.events()].count("review_invoked")
    if maker == "plain":
        assert (route(reply)["mode"], linked) == ("fast", 1)
    else:
        assert (route(reply)["mode"], linked) == ("slow", 0)


@pytest.mark.parametrize("door", ["python", "mcp"])
def test_a_init_reentry_never_reclaims_the_first_decision(disk, monkeypatch, door):
    disk.host.mount("fast")
    seen = []

    def reentered(self, trigger, checkpoint, **kw):
        review = session_frame.Review(self.boundary, trigger, checkpoint, **kw)
        seen.append((review.mode, getattr(review.mode_result, "event_id", None)))
        review.__init__(self.boundary, trigger, checkpoint, **kw)
        seen.append((review.mode, getattr(review.mode_result, "event_id", None)))
        return review
    monkeypatch.setattr(session_frame.Frame, "open_review", reentered)
    with session_frame.use(disk.frame), disk.frame.entry("tool_review_patch", "d" * 64, "e" * 64):
        in_entry(disk, door)
    assert seen[0][0] == "fast", "precondition: the first construction opens fast"
    assert not (seen[1][0] == "fast" and seen[1][1] == seen[0][1])
    links = [e.data.get("mode_event") for e in disk.events() if e.kind == "review_invoked"]
    assert seen[0][1] not in links or seen[1][0] != "fast"


# LIMIT (L2): repair 2's Review.__new__ needs `boundary`, so the copy protocol (cls.__new__(cls)) now raises.
@pytest.mark.xfail(strict=True, reason="w2b-p2 reviewer-recorded limit L2-review-shallow-copy; 0.5.0 known limit")
def test_a_limit_shallow_copy_of_a_review_still_works(disk):
    review = build(disk)
    duplicate = copy.copy(review)
    assert duplicate.boundary is review.boundary and duplicate.mode == review.mode


# --- (c) records the released 0.4.0 writer wrote stay readable -----------------------------------------------------

WRITER_040 = r'''
import json, sys
from g6.harness.workflow import record
from g6.harness.workflow_boundary import EventBoundary
from g6.harness.shared_budget import SharedBudget, SLOW_REVIEW, FAST_REVIEW
project, task, sid = sys.argv[1:4]
held = record.ProjectRecord(project)
run = held.start_run(task, "tool_calls", "v040-writer", baseline_sha256="c" * 64)
statuses = []
for ceilings in (SLOW_REVIEW, FAST_REVIEW):
    meter = SharedBudget(ceilings, EventBoundary(held, task, run, sid, "repair"), scope="review")
    statuses.append(meter.snapshot().status)
    meter._cleanup_confirmed = True
    statuses.append(meter.snapshot(complete=True).status)
print("RESULT " + json.dumps([run, statuses]))
'''


def test_c_review_snapshots_written_by_the_released_040_writer_stay_readable(tmp_path, monkeypatch):
    released = tmp_path / "v040"
    released.mkdir()
    with tarfile.open(fileobj=io.BytesIO(git("archive", V040, "src", binary=True))) as stream:
        stream.extractall(released, filter="data")
    project, task, sid = "1" * 64, "2" * 64, "3" * 64
    env = dict(os.environ, PYTHONPATH=str(released / "src"), G6_WORKFLOW_RECORD="on", PYTHONDONTWRITEBYTECODE="1")
    out = subprocess.run([sys.executable, "-c", WRITER_040, project, task, sid], cwd=tmp_path, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=90)
    line = next((x for x in out.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, out.stdout[-2000:]
    run, statuses = json.loads(line[len("RESULT "):])
    assert statuses == ["written"] * 4
    held = record.ProjectRecord(project)
    rows = [e for e in held.events(task=task, run=run) if e.kind == "budget_snapshot"]
    assert len(rows) == 4 and {type(e.data["complete"]) for e in rows} == {bool}
    assert {e.data["complete"] for e in rows} == {True, False} or {e.data["complete"] for e in rows} == {False}
    effective, status = session_frame.effective_review_meters(held, task, run)
    assert status is None, "a record the released writer wrote is unreadable after upgrade"
    slow = [e.event_id for e in rows if e.data["max_requests"] == SLOW_REVIEW.requests]
    assert sorted(e.event_id for e in effective) == sorted(slow)


def released_schema():
    spec = importlib.util.spec_from_loader("typed_schema_040", loader=None)
    module = importlib.util.module_from_spec(spec)
    exec(git("show", V040 + ":src/g6/harness/workflow/typed_schema.py"), module.__dict__)
    return module


@pytest.mark.parametrize("case", list(BAD), ids=list(BAD))
def test_c_every_shape_now_unreadable_was_unwritable_by_040(case):
    """HEAD-unreadable shapes are a subset of what 0.4.0's write-time validation refused."""
    schema = released_schema()
    field, value = BAD[case]
    payload = dict(w_version=1, session_id="b" * 64, seq=0, phase="repair", scope="review", meter_id="a" * 64,
                   max_seconds=300, max_requests=10, max_runs=30, requests=0, runs=0, seconds=0.0, complete=True)
    assert schema.validate("budget_snapshot", payload) == ()
    setter(field, value)(payload)
    assert schema.validate("budget_snapshot", payload) != ()


def test_c_040_writes_budget_snapshots_only_through_validated_paths():
    hits = sorted({line.split(":")[1] for line in git("grep", "-n", "budget_snapshot", V040, "--", "src").splitlines()
                   if line.split(":")[1].endswith(".py")})
    assert hits == ["src/g6/harness/self_view.py", "src/g6/harness/shared_budget.py",
                    "src/g6/harness/workflow/typed_schema.py", "src/g6/harness/workflow/typed_writer.py"]
    budget = git("show", V040 + ":src/g6/harness/shared_budget.py")
    assert "requests=self.requests" in budget and "max_seconds=self.ceilings.seconds" in budget
    assert "complete=bool(" in budget and 'self._write("budget_snapshot", data)' in budget
    writer = git("show", V040 + ":src/g6/harness/workflow/typed_writer.py")
    body = writer[writer.index("def append_typed("):]
    assert body.index("reasons = schema.validate(kind, payload)") < body.index("return WriteResult(\"missing\", missing=reasons)")
    anchor = writer[writer.index("def _limit("):writer.index("def append_typed(")]
    assert 'scope="session"' in anchor and "requests=0" in anchor and "max_seconds=0" in anchor


# --- (d) the lead note's digest re-audit -------------------------------------------------------------------------

def init_digests(source):
    return [hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.FunctionDef) and node.name == "__init__"
            and "_NO_OPENING_BASELINE" in ast.unparse(node)]


def test_d_digests_match_the_named_revisions():
    path = ":src/g6/harness/session_frame.py"
    assert init_digests(git("show", BASE + path)) == [OLD_INIT]
    assert init_digests(git("show", REPAIR2 + path)) == [REVIEWED_INIT]
    assert init_digests(git("show", DOC + path)) == [REVIEWED_INIT]


def test_d_new_digest_is_the_loaded_review_init():
    source = Path(session_frame.__file__).read_text(encoding="utf-8-sig")
    assert init_digests(source) == [NEW_INIT]
    node = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ClassDef) and n.name == "Review")
    new = next(n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == "__new__")
    assert "_cold_events" in ast.unparse(new)


def test_d_lead_note_weakens_no_assertion():
    files = ["tests/_review_w2bp2fu3r3/test_review3.py", "tests/harness/test_w2b_p2_fu3_repair2c.py"]
    for name in files:
        before, after = (ast.parse(git("show", rev + ":" + name)) for rev in (REPAIR2, LN))
        count = lambda tree: {n.name: sum(isinstance(c, ast.Assert) for c in ast.walk(n))  # noqa: E731
                              for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        assert count(before) == count(after), name
    removed = [line for line in git("diff", "--unified=0", REPAIR2, LN, "--", *files).splitlines()
               if line.startswith("-") and not line.startswith("---")]
    assert len(removed) == 3 and sum(OLD_INIT in line for line in removed) == 2
    assert "max_seconds=ceilings.seconds, max_requests=ceilings.requests, max_runs=ceilings.runs)" in removed[1]
    assert git("diff", "--stat", "bb5ae45e", DOC, "--", "tests/_review_w2bp2fu4r1") == ""


# --- (e) the doc --------------------------------------------------------------------------------------------------

def test_e_doc_states_the_ruled_meter_and_baseline_rules():
    doc = git("show", DOC + ":docs/product_global_specs/w2_control_contract.md")
    assert "Slow or committed snapshots count with `complete=True` or `complete=False`." in doc
    assert ("Only missing `requests` or `max_seconds`, or non-bool `complete`, makes the\n"
            "whole record `G6_E_WORKFLOW_RECORD_UNREADABLE`.") in doc
    assert "history captured before initialization" in doc
    assert "reading unknown" not in doc
