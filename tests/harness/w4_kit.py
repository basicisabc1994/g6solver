# SPDX-License-Identifier: Apache-2.0
"""Local installation and record fixtures; no provider or client is run."""
import pytest


@pytest.fixture
def installation(tmp_path, monkeypatch):
    import g6
    from g6.distill import protection_gate
    from g6.self_training import merge_gate

    root = tmp_path / "install"
    sources = {
        "g6/__init__.py": "",
        "g6/sample/rule_gate.py": "from .supplier import decide\n",
        "g6/sample/supplier.py": "def decide():\n    return True\n",
        "g6/sample/consumer.py": "from .rule_gate import decide\n",
        "g6/sample/__init__.py": "",
        "g6/pinned.py": "x = 1\n",
        "g6/core/stop.py": "x = 1\n",
        "task.py": "x = 1\n",
        "runtime/bounds.json": "{}\n",
    }
    for rel, source in sources.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8", newline="\n")
    monkeypatch.setattr(g6, "__file__", str(root / "g6/__init__.py"))
    monkeypatch.setattr(merge_gate, "certificate_bound", lambda: (frozenset({"g6/pinned.py"}), ()))
    monkeypatch.setattr(protection_gate, "package_sources", lambda: {
        "src/" + p: s for p, s in sources.items() if p.startswith("g6/")})
    return root


@pytest.fixture
def boundary(tmp_path, monkeypatch):
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    from tests.workflow.kit import PROJECT, TASK, started

    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord(PROJECT)
    return EventBoundary(record, TASK, started(record), "c" * 64, "unknown")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def typed_events(boundary):
    from g6.harness.workflow.typed_schema import validate

    events = [e for e in boundary.record.events() if "w_version" in e.data]
    for event in events:
        assert validate(event.kind, event.data) == (), event.kind
    return events


def skip_limited(error):
    pytest.skip(f"sandbox-limited: {type(error).__name__}: {error}")
