"""Offline real-process file-CAS/OS-lock controls; all paths supplied by tests."""
import json
import os
from pathlib import Path
import sys
import time

from g6.abstraction import Library
from g6.abstraction.abstractions import from_spec

mode, state, ready, resume = sys.argv[1:]
ready, resume = Path(ready), Path(resume)


def barrier():
    ready.write_text("ready")
    deadline = time.monotonic() + 15
    while not resume.exists():
        if time.monotonic() > deadline:
            raise RuntimeError("parent failed to release worker")
        time.sleep(.02)


if mode == "crash-lock":
    from g6.abstraction.library import _state_lock
    with _state_lock(state):
        barrier()
        os._exit(0)  # No Python context-manager cleanup: OS must release lock.
elif mode == "stale-save":
    library, domains = Library.load(state)
    barrier()
    parent = next(iter(library.entries.values()))
    library.evaluate(from_spec(parent.spec), domains[parent.domain_name], budget=20,
                     force=True, supersedes=parent.entry_id, expected_successor=parent.superseded_by)
    try:
        library.save(state, domains)
        print(json.dumps({"saved": True}))
    except ValueError as exc:
        print(json.dumps({"saved": False, "error": type(exc).__name__}))
else:
    raise ValueError(mode)
