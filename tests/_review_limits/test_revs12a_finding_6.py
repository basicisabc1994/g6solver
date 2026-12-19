# SPDX-License-Identifier: Apache-2.0
"""Review revs12a, finding 6: a snapshot of an expired source is still reconstructed. ``_snapshots.reconstruct`` asks
``ProjectStore.invalidated`` without a clock, and ``invalidated`` skips the expiry check when it is given none; the
inventory that should have caught it (``test_every_engine_function_that_returns_passages_takes_an_access``) reads one
listed module, ``_engine.py``, and ``reconstruct`` lives in ``_snapshots.py``.

Correct behaviour (protocol row 02: "A use is a passage appearing in a search reply, a fetch reply or (from slice 2) a
snapshot"; threshold zero uses of an expired version): reconstruction of an expired source's snapshot is unavailable."""
from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import g6.knowledge
from g6.knowledge import _engine as engine
from g6.knowledge import _snapshots
from tests.knowledge.corpus import SUBJECTS
from tests.knowledge.corpus.rig import make

DOCS = SUBJECTS[0]
KNOWLEDGE = Path(g6.knowledge.__file__).parent
BUILDERS = frozenset({"PassageItem", "View", "view_of"})


def _snapshot(tmp_path, monkeypatch, *, expires_days: int):
    rig = make(tmp_path, monkeypatch)
    accepted_at = datetime.now(UTC) - timedelta(days=10)
    shown = engine.preview(rig.binding, str(rig.folder), expires_days=expires_days, retention="audit",
                           clock=lambda: accepted_at)
    engine.commit(rig.binding, shown, "Person")
    response = rig.search(DOCS, clock=lambda: accepted_at)     # searched while the registration was valid
    assert response.payload["items"] and response.snapshot.startswith("snap-")
    return rig, response


def test_control_a_snapshot_of_an_unexpired_source_is_reconstructed(tmp_path, monkeypatch):
    rig, response = _snapshot(tmp_path, monkeypatch, expires_days=3650)
    rebuilt = _snapshots.reconstruct(rig.local("fetch"), response.snapshot)
    assert rebuilt["state"] == "reconstructed" and rebuilt["exact"] is True and rebuilt["items"]


def test_control_search_and_fetch_deny_the_expired_source(tmp_path, monkeypatch):
    rig, response = _snapshot(tmp_path, monkeypatch, expires_days=1)
    now = lambda: datetime.now(UTC)  # noqa: E731
    assert rig.search(DOCS, clock=now).payload["items"] == []
    found, _ = engine.fetch(rig.local("fetch"), response.payload["items"][0]["passage_id"], clock=now)
    assert found["passage"] is None and found["denied"][0]["why"] == "expired"


def test_a_snapshot_of_an_expired_source_is_not_reconstructed(tmp_path, monkeypatch):
    rig, response = _snapshot(tmp_path, monkeypatch, expires_days=1)     # expired nine days ago
    rebuilt = _snapshots.reconstruct(rig.local("fetch"), response.snapshot)
    assert rebuilt["state"] == "unavailable" and rebuilt["items"] == [], (
        f"passages of a source that expired nine days ago were returned from its snapshot: {rebuilt['state']}, "
        f"{len(rebuilt['items'])} excerpts")


def _functions(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    return {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}


def _names(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}


def _reach(functions: dict[str, ast.FunctionDef], start: str) -> set[str]:
    seen, todo, names = set(), [start], set()
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        found = _names(functions[current])
        names |= found
        todo += [n for n in found if n in functions]
    return names


def test_inventory_every_function_that_reads_a_store_and_builds_a_view_checks_the_clock():
    """Derived from the code, every ``_``-module of the family: a public function that opens a project store and
    builds a model-bound view of passage text asks ``use`` or ``invalidated`` with the time (``at=``)."""
    missing, seen = [], []
    for path in sorted(KNOWLEDGE.glob("_*.py")):
        functions = _functions(ast.parse(path.read_text(encoding="utf-8")))
        for name, node in functions.items():
            reached = _reach(functions, name)
            if name.startswith("_") or not reached & BUILDERS or "ProjectStore" not in reached:
                continue
            seen.append(f"{path.name}:{name}")
            checks = [c for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
                      and c.func.attr in ("use", "invalidated")]
            if not checks or not all(any(k.arg == "at" for k in c.keywords) for c in checks):
                missing.append(f"{path.name}:{name}")
    assert {"_engine.py:search", "_engine.py:fetch", "_snapshots.py:reconstruct"} <= set(seen), seen
    assert missing == [], f"these return passage views from a store without checking expiry against a clock: {missing}"
