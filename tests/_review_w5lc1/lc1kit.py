"""Lifecycle follow-up review 1 helpers. Self-contained: a real record on disk, nothing from the checkout's tests."""
import hashlib
import json
import pathlib
from contextlib import contextmanager

from g6.harness.workflow import policy, typed_schema, typed_writer
from g6.harness.workflow.record import ProjectRecord
from g6.harness.workflow.session_store import session_path


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc1 project")
TASK, OTHER_TASK, THIRD_TASK = sha("lc1 task one"), sha("lc1 task two"), sha("lc1 task three")
SESSION, OTHER_SESSION = "c" * 64, "e" * 64
BASE = sha("baseline")
COMMON = ("w_version", "session_id", "seq", "phase", "invocation_id", "elapsed_ms")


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


def index_path(record, session=SESSION):
    return session_path(record, session)


def usage_path(record, session=SESSION):
    return session_path(record, session).with_name(session + policy.SESSION_ACCOUNTING)


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def data_files(root):
    """Every file under the project's folder that is not a lock, by its path below the folder."""
    return sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*")
                  if p.is_file() and not p.name.endswith(policy.LOCK)) if root.exists() else []


def names_anywhere(root, *needles):
    """The data files (locks apart) under ``root`` whose name or bytes hold any of ``needles``."""
    found = []
    for path in (root.rglob("*") if root.exists() else ()):
        if path.is_file() and not path.name.endswith(policy.LOCK):
            body = path.read_bytes()
            if any(needle in path.name or needle.encode() in body for needle in needles):
                found.append(path.name)
    return sorted(found)


@contextmanager
def unlink_refused(monkeypatch, *names):
    """While inside: removing a file with one of these names fails as a file open elsewhere does on Windows."""
    real = pathlib.Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name in names:
            raise PermissionError("in use")
        return real(self, *args, **kwargs)
    monkeypatch.setattr(pathlib.Path, "unlink", unlink)
    try:
        yield
    finally:
        monkeypatch.setattr(pathlib.Path, "unlink", real)
