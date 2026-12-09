# SPDX-License-Identifier: Apache-2.0
"""Reentrant bookkeeping for session locks already held in this synchronous call."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from g6.harness.workflow import policy
from g6.workforce.receipt_store import _locked

_locks: ContextVar[frozenset[Path]] = ContextVar("workflow_session_locks", default=frozenset())


@contextmanager
def held(*paths):
    token = _locks.set(_locks.get() | set(paths))
    try:
        yield
    finally:
        _locks.reset(token)


@contextmanager
def session_gate(index, *, session, locker=None):
    path = index.with_name(session + policy.SESSION_WRITER)
    if path in _locks.get():
        yield
    else:
        with (_locked(path) if locker is None else locker(path)), held(path):
            yield
