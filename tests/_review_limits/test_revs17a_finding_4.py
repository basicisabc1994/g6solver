# SPDX-License-Identifier: Apache-2.0
"""revs17a finding 4: a loop run's duration is clocked from the first time the adapter sees the run, which is after
the first step has already run (g6.mcp.workflow.stepped calls the step, then the adapter). A loop that stops in its
first observed step is recorded with a measured run_seconds of zero, whatever the step took."""
from __future__ import annotations

import types

from revs17a_kit import TASK_TEXT, Step, ago, loop_state, make_repo

from g6.harness.workflow import adapters
from g6.harness.workflow import record as rec
from g6.harness.workflow.friction import friction


def test_run_that_stops_in_its_first_step_has_no_measured_zero_duration(on, tmp_path, monkeypatch):
    clock = types.SimpleNamespace(now=1000.0)
    monkeypatch.setattr(adapters, "time", types.SimpleNamespace(monotonic=lambda: clock.now))
    repo, session = make_repo(tmp_path / "repo"), tmp_path / "session-a"
    session.mkdir()
    clock.now += 60.0          # the one step (its review included) took a minute before the adapter is called
    done = loop_state(1, done=True, ending="clean")
    assert adapters.observe_loop(repo, TASK_TEXT, session, done, Step("stop", "clean"), at=ago()) == ""
    project, task = adapters.identities(repo, TASK_TEXT)
    events = rec.ProjectRecord(project).events(task=task)
    returned = next(e for e in events if e.kind == "report_returned")
    seconds = returned.data.get("run_seconds")
    # correct behaviour: a span whose beginning this process did not clock is not measured (absent and named), or it
    # is the span the run took; it is never a measured zero
    assert seconds is None and "run_seconds" in returned.missing or seconds >= 60.0, \
        f"run_seconds recorded as measured: {seconds}; missing: {returned.missing}"
    assert friction(events).wall_seconds != 0.0
