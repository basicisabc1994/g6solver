# SPDX-License-Identifier: Apache-2.0
"""Reply construction must not add lazy-import time to the review's measured work."""
import builtins
from pathlib import Path
from types import SimpleNamespace

from g6.harness import patch_review


def test_reply_timing_excludes_producer_startup(monkeypatch):
    clock = [12.125]
    delayed = False
    original_import = builtins.__import__

    def delayed_import(name, globals=None, locals=None, fromlist=(), level=0):
        nonlocal delayed
        if not delayed and name == "g6.harness" and "verification_search" in (fromlist or ()):
            delayed = True
            clock[0] += 5.0
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", delayed_import)
    monkeypatch.setattr(patch_review, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    change = SimpleNamespace(repo=Path("."), base_commit="c" * 40, files=["app.py"])
    reply = patch_review._reply(change, [], [], [], [], [], [], {}, {}, [], "b" * 64,
                                "", {}, 10.0, config={"propose": False})
    assert clock[0] == 17.125
    assert reply["assessment"]["scope"]["seconds"] == 2.125
