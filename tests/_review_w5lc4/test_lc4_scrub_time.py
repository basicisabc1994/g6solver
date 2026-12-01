"""Review 4, finding LC4-10 (limit to state): a deletion's scrub can set a session file's time earlier than it was.

The policy: "A rewrite G6 makes for another reason (a deletion's scrub, a restore after a failed removal) gives the file
back the time it had. ... G6 itself never sets the time earlier than it was." `_change_session_files` saves
`path.stat().st_mtime`, a float (about 0.24 microseconds apart near 2020), and restores it with `os.utime(path,
(float, float))`; a time with finer digits comes back rounded, here 100 ns earlier. The effect is tiny (the file
can expire that much sooner); the sentence is absolute. `os.utime(ns=...)` with `st_mtime_ns` restores it exactly.
"""
import hashlib
import json
import os

from g6.harness.workflow import lifecycle, policy, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 scrub time project")
TASK, OTHER_TASK = sha("lc4 scrub time task"), sha("lc4 scrub time other")
SESSION = "c" * 64
COMMON = ("w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms")


def sample(kind):
    def value(spec):
        return {"H": "a" * 64, "U": 1, "N": 0.5, "P": 0.5, "B": False, "H[]": ["a" * 64]}.get(
            spec, spec[2:-1].split(",")[0])
    return {key: value(spec) for key, spec in typed_schema.REGISTRY[kind].items()
            if key not in COMMON and not spec.endswith("?")}


def a_shared_session_last_written_for_the_task(ns):
    record = ProjectRecord(PROJECT)
    other = record.start_run(OTHER_TASK, "loop_session", "origin-2", baseline_sha256=sha("b"))
    run = record.start_run(TASK, "loop_session", "origin", baseline_sha256=sha("b"))
    for task, ident in ((OTHER_TASK, other), (TASK, run)):
        assert typed_writer.append_typed(record, task, ident, "hook_observed", session_id=SESSION, phase="unknown",
                                         data=sample("hook_observed")).status == "written"
    index = session_path(record, SESSION)
    assert json.loads(index.read_text())["current_task"] == TASK
    os.utime(index, ns=(ns, ns))
    return index


def test_lc4_10_a_scrub_never_sets_the_index_time_earlier(home):
    ns = 1_600_000_000_000_000_100                        # 2020-09-13, one 100 ns tick past a whole second
    index = a_shared_session_last_written_for_the_task(ns)
    before = index.stat().st_mtime_ns
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    assert json.loads(index.read_text())["current_task"] == OTHER_TASK   # the scrub rewrote it
    assert index.stat().st_mtime_ns >= before, (before, index.stat().st_mtime_ns)


def test_lc4_10_control_a_time_on_a_whole_second_comes_back_exactly(home):
    ns = 1_600_000_000_000_000_000
    index = a_shared_session_last_written_for_the_task(ns)
    before = index.stat().st_mtime_ns
    assert lifecycle.delete(PROJECT, scope="task", ident=TASK, by="person")["status"] == "deleted"
    assert json.loads(index.read_text())["current_task"] == OTHER_TASK
    assert index.stat().st_mtime_ns == before
