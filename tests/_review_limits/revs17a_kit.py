# SPDX-License-Identifier: Apache-2.0
"""Helpers for the revs17a review tests: synthetic ids, a throwaway git repository, no real task or repository text."""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

from g6.harness.workflow import record as rec


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT, TASK = sha("revs17a project"), sha("revs17a task")
TASK_TEXT = "make the widget count stable"


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(rec.TIME_FORMAT)


def ago(days: float = 0, seconds: float = 0) -> str:
    return stamp(datetime.now(UTC) - timedelta(days=days, seconds=seconds))


def event(run: str, kind: str, native: str, *, at: str, project: str = PROJECT, task: str = TASK,
          provenance: str = "host_observed", data: dict | None = None) -> rec.Event:
    return rec.Event(project=project, task=task, run=run, event_id=rec.event_id(run, kind, native), kind=kind, at=at,
                     provenance=provenance, sources=(rec.workflow_source(project),), baseline_sha256="",
                     artifact_sha256="", data=data or {})


def make_repo(folder):
    # ADAPTED: synthetic repository identity plumbing avoids git writes in the builder sandbox.
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    return folder


class Step:
    """A loop step as the adapters read it."""

    def __init__(self, action: str, ending: str = "", code: str = "") -> None:
        self.action, self.ending, self.code = action, ending, code
        # ADAPTED: stopped review fixtures carry the report text exposed by today's Step API.
        self.text = "synthetic review report" if action == "stop" else ""


def loop_state(reviews: int, *, done: bool = False, ending: str = "") -> dict:
    state = {"reviews": [{"n": n, "verdict": "defect", "file": f"g6_review_{n}/test_a.py", "rule": "r", "why": "w",
                          "results": {"g6_review_1/test_a.py": "failed"}, "patch": sha(f"patch {n}")}
                         for n in range(1, reviews + 1)],
             "rounds": [{"failing": ["tests/test_a.py::test_one"], "text": "", "tree": None}][:reviews]}
    if done:
        state.update(done=True, ending=ending, code="")
    return state
