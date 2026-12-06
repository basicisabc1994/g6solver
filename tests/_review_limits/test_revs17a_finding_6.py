# SPDX-License-Identifier: Apache-2.0
"""revs17a finding 6: what the Stop hook's adapter writes when nothing was reviewed, and on each later turn end.
(a) A stop with no report (the loop's "nothing changed" stop carries a note and no text) is recorded as
report_returned. (b) Every hook run is a new process, and each replay of an ended session in a new process adds one
run_resumed entry with the time of that turn end."""
from __future__ import annotations

from revs17a_kit import TASK_TEXT, Step, ago, loop_state, make_repo

from g6.harness.workflow import adapters
from g6.harness.workflow import record as rec


def _events(repo):
    project, task = adapters.identities(repo, TASK_TEXT)
    return rec.ProjectRecord(project).events(task=task)


def test_stop_with_no_report_is_not_recorded_as_a_report_returned(on, tmp_path):
    repo, session = make_repo(tmp_path / "repo"), tmp_path / "session-a"
    session.mkdir()
    # completion_loop's stop when the turn changed no Python: Step(STOP, code=NO_PYTHON, note=..., ending="untested"),
    # with no text; the hook then shows the note only, and no review ran
    from g6.harness import completion_loop as loop

    nothing = Step(loop.STOP, "untested", loop.NO_PYTHON)
    nothing.text, nothing.note = "", loop.NOTHING_CHANGED
    assert adapters.observe_loop(repo, TASK_TEXT, session, {}, nothing, at=ago()) == ""
    kinds = [e.kind for e in _events(repo)]
    # correct behaviour: no report was returned, so none is recorded (the feedback question keys on this event)
    assert "report_returned" not in kinds, kinds


def test_replaying_an_ended_session_in_new_processes_adds_nothing(on, tmp_path, monkeypatch):
    repo, session = make_repo(tmp_path / "repo"), tmp_path / "session-a"
    session.mkdir()
    done = loop_state(1, done=True, ending="clean")
    counts = []
    for number in range(4):                      # four Stop-hook processes: the one that ended the loop, then three turns
        monkeypatch.setattr(adapters, "PROCESS", f"{number:032x}")
        adapters._started.clear()
        assert adapters.observe_loop(repo, TASK_TEXT, session, done, Step("stop", "clean"), at=ago()) == ""
        counts.append(len(_events(repo)))
    # correct behaviour (the adapter's own words): replaying the same state adds nothing
    assert counts[1] == counts[2] == counts[3], f"entries after each replay: {counts}"
