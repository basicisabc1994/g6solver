"""Review 3 helpers. Self-contained: nothing is imported from the reviewed checkout's tests."""
import hashlib
import json
from datetime import UTC, datetime, timedelta

from g6.harness.workflow import policy, typed_schema, typed_writer
from g6.harness.workflow.record import TIME_FORMAT, ProjectRecord
from g6.harness.workflow.session_store import session_path


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("review3 project")
TASK, OTHER_TASK = sha("review3 task one"), sha("review3 task two")
SESSION, OTHER_SESSION = "c" * 64, "e" * 64
BASE = sha("baseline")
COMMON = ("w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms")


def stamp(moment):
    return moment.strftime(TIME_FORMAT)


def sample(kind, **changes):
    """One valid payload for ``kind``: required fields only, built from the registry's own type letters."""
    def value(spec):
        return {"H": "a" * 64, "U": 1, "N": 0.5, "P": 0.5, "B": False, "H[]": ["a" * 64]}.get(
            spec, spec[2:-1].split(",")[0])
    payload = {key: value(spec) for key, spec in typed_schema.REGISTRY[kind].items()
               if key not in COMMON and not spec.endswith("?")}
    payload.update(changes)
    return payload


def new_record():
    return ProjectRecord(PROJECT)


def start(record, origin="origin-a", *, task=TASK, at=None):
    return record.start_run(task, "loop_session", origin, baseline_sha256=BASE, at=at)


def send(record, run, *, kind="hook_observed", data=None, session=SESSION, task=TASK, phase="unknown", **kwargs):
    return typed_writer.append_typed(record, task, run, kind, session_id=session, phase=phase,
                                     data=sample(kind) if data is None else data, **kwargs)


def close_data(**changes):
    return sample("session_close", **{"turn_count": 0, "entry_count": 0, "event_count": 1,
                                      "inventories_complete": True, "meter_complete": True, **changes})


def index_path(record, session=SESSION):
    return session_path(record, session)


def usage_path(record, session=SESSION):
    return session_path(record, session).with_name(session + policy.SESSION_ACCOUNTING)


def index(record, session=SESSION):
    path = index_path(record, session)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def usage(record, session=SESSION):
    path = usage_path(record, session)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def typed_on_disk(record, session=SESSION):
    return [e for e in record.events() if e.data.get("w_version") == 1 and e.data.get("session_id") == session]


def far(days):
    return datetime.now(UTC) + timedelta(days=days)
