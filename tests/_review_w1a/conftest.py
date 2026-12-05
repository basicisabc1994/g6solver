"""Review 1 of W1a: fixtures. Every test gets a G6_HOME of its own under pytest's tmp_path; nothing real is read."""
import hashlib

import pytest


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT, TASK, BASE = _sha("w1a review project"), _sha("w1a review task"), _sha("w1a review baseline")


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "g6-home"
    monkeypatch.setenv("G6_HOME", str(path))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    monkeypatch.delenv("G6_PROBE_CUSTODY", raising=False)
    return path


@pytest.fixture
def session(home):
    """The folder the product itself names for a session, under the test's own home."""
    from g6.harness.completion_hook import folder
    return folder("w1a-review-session")


@pytest.fixture
def boundary(home):
    """A real project record with one started run: the typed writer's own store, not a stand-in."""
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "origin-a", baseline_sha256=BASE)
    return EventBoundary(record, TASK, run, "c" * 64, "unknown")


@pytest.fixture
def typed_events():
    def read(boundary):
        from g6.harness.workflow.typed_schema import validate
        events = [e for e in boundary.record.events() if "w_version" in e.data]
        for event in events:
            assert validate(event.kind, event.data) == (), event.kind
        return events
    return read
