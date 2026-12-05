# SPDX-License-Identifier: Apache-2.0
"""Independent review, part 3: lifetimes."""
from datetime import timedelta

from g6.harness.workflow import lifecycle, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path
from tests.workflow.kit import PROJECT, T0, TASK, at, event, started
from tests.workflow.w5_contract_fixture import sample

SESSION = "c" * 64


def send(record, run, *, kind="hook_observed", session=SESSION, task=TASK, **kwargs):
    payload = sample(kind)
    for name in ("w_version", "session_id", "seq", "phase"):
        payload.pop(name, None)
    return typed_writer.append_typed(record, task, run, kind, session_id=session, phase="unknown", data=payload,
                                     **kwargs)


# -- R-11: a session index outlives its 180 days for as long as its task has any newer run ----------------------------
def test_r11_an_index_whose_events_all_expired_goes_at_expiry(home):
    record = ProjectRecord(PROJECT)
    run = started(record)
    assert send(record, run, at=at()).status == "written"
    late = started(record, "session-late", days=300)                    # the same task, used again, no typed event
    assert record.append(event(late, "legacy_kind", "n", days=300, data={"count": 1}))
    path = session_path(record, SESSION)
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=400))             # the session's one event is 400 days old
    assert record.runs(TASK) == (late,)                                 # its run went, the later run stays
    assert not path.exists()


# -- R-7 (consequence): an unpadded time makes expiry pick the wrong newest entry -------------------------------------
def test_r7_a_run_is_not_expired_while_its_newest_event_is_inside_the_period(home):
    record = ProjectRecord(PROJECT)
    run = record.start_run(TASK, "loop_session", "session-a", baseline_sha256="0" * 64, at="2026-09-01T00:00:00Z")
    send(record, run, at="2026-9-1T0:0:0Z")                             # as text, later than any "2026-1..." time
    assert send(record, run, at=at()).status == "written"               # 2026-11-01: the true newest entry
    lifecycle.expire(PROJECT, now=T0 + timedelta(days=130))             # 130 days after it, 191 after 1 September
    assert record.runs(TASK) == (run,)
