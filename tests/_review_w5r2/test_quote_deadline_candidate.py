"""Candidate C2: observational quote appends must stop starting at the deadline.

The append seam models a slow local record; there is no real waiting, IO, git,
provider call or model. A cooperative window must be checked between appends.
"""
from types import SimpleNamespace

from g6.core import component_process
from g6.harness import model_free_probes as probes, session_frame, source_quotes


def exercise(monkeypatch, *, bound):
    clock, starts = [0.0], []
    monkeypatch.delenv("G6_W1_MODEL_FREE_PROBES", raising=False)
    monkeypatch.delenv("G6_W1_REVIEW", raising=False)
    monkeypatch.setattr(probes, "_clock", lambda: clock[0])
    monkeypatch.setattr(component_process.time, "monotonic", lambda: clock[0])
    change = SimpleNamespace(files=["words.py"], base_commit="b" * 40)
    raw = b"example"
    quote = probes._blob_quote(raw, "words.py", None, "base_test")
    tree = SimpleNamespace(change=change, _model_free_blobs={(change.base_commit, "words.py"): raw})
    # Derived.quotes also keeps offers cut by the six-instance cap. Eight
    # observations is within the size of an ordinary derived input set.
    derived = probes.Derived(quotes={"probe": [dict(quote) for _ in range(8)]})
    monkeypatch.setattr(probes.vt.Tree, "read", lambda *a, **kw: tree)
    monkeypatch.setattr(probes, "derive", lambda *a, **kw: derived)
    monkeypatch.setattr(probes.vt, "prepare", lambda *a, **kw: probes.vt.Prepared())
    monkeypatch.setattr(probes.vs, "search", lambda *a, **kw: probes.vs.Search())

    def record(*args, **kwargs):
        starts.append(clock[0])
        # One typed append has several unguarded locks and record reads. This
        # is simulated elapsed time, not a sleep or an actual stalled write.
        clock[0] += 40.0
        return SimpleNamespace(status="written")

    monkeypatch.setattr(source_quotes, "record", record)
    frame = SimpleNamespace(boundary="synthetic-boundary") if bound else None
    with session_frame.use(frame):
        result = probes.stage("synthetic", change, config={}, deadline=300.0,
                              artifact="a" * 64, before={})
    return starts, clock[0], result


def test_bound_quote_observations_never_start_after_probe_cap(monkeypatch):
    starts, elapsed, result = exercise(monkeypatch, bound=True)
    # Single already-started filesystem operations may finish late. This checks
    # distinct later appends, so it does not challenge that documented limit.
    assert all(start < 60.0 for start in starts), (starts, elapsed, result.not_reached)


def test_control_no_frame_starts_no_observation_and_preserves_time(monkeypatch):
    starts, elapsed, result = exercise(monkeypatch, bound=False)
    assert starts == [] and elapsed == 0.0
    assert result.search.reasons == []
