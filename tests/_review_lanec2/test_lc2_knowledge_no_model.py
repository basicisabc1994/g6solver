"""The Context Engine with no semantic caller anywhere: what the release answered, the repair must answer.

Uses the tree's own rig (``tests/knowledge/corpus/rig.py``; run from the tree's root) over notes this file writes.
Only the local SQLite index is used (``backends=()``); every socket connection but loopback is refused.

* ``_planner.run``: "``reformulate`` is a model caller, used only when ``limits.model_calls`` allows". The
  reformulation caller is the library caller's own, passed explicitly (as the debate judge's is, ruling S-8a); the
  release bounds it by ``limits.model_calls`` alone.
* ``engine.search``: fusion is given every backend hit and the renderer decides which may be used; a presentation
  group that holds a passage the search could not use is not shown.
"""
from __future__ import annotations

import json
import socket

import pytest

rig_module = pytest.importorskip("tests.knowledge.corpus.rig", reason="run from the tree's root: its rig is needed")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    connect = socket.socket.connect

    def local_only(self, address, *args, **kwargs):
        host = address[0] if isinstance(address, tuple) and address else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise ConnectionRefusedError(f"the lane-c2 review tests reach no network service: {address!r}")
        return connect(self, address, *args, **kwargs)

    def refuse(*args, **kwargs):
        raise ConnectionRefusedError("the lane-c2 review tests reach no network service")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", local_only)


def _rig(tmp_path, monkeypatch, notes: dict[str, str]):
    rig = rig_module.make(tmp_path, monkeypatch, build=False)
    rig.folder.mkdir(parents=True, exist_ok=True)
    for name, text in notes.items():
        (rig.folder / name).write_text(text, encoding="utf-8")
    rig.add(backends=())
    return rig


def _reformulator():
    from g6.core.llm import FakeLLM

    asked = []

    def propose(system, user):
        asked.append(json.loads(user)["query"])
        return json.dumps({"query": f"zeta{len(asked)}"})

    return FakeLLM(propose)


@pytest.mark.parametrize("allowed", [10, 3])
def test_reformulation_is_bounded_by_the_plans_own_limit(tmp_path, monkeypatch, allowed):
    """``allowed=3`` is the control (both trees make 3); ``allowed=10`` is the case."""
    from g6._context_engine import _planner
    from g6._context_engine._planner import Limits

    rig = _rig(tmp_path, monkeypatch, {f"note{n}.md": f"zeta{n} is the code word of note number {n}.\n"
                                       for n in range(14)})
    caller = _reformulator()
    limits = Limits(model_calls=allowed, searches=100, seconds=120.0)
    _, event, _ = _planner.run(rig.local("plan"), "zeta0", ["omega quartz requirement"], limits=limits,
                               reformulate=caller, clock=lambda: rig_module.NOW)
    assert len(caller.calls) == allowed, (
        f"limits.model_calls={allowed}; the plan asked its reformulation caller {len(caller.calls)} time(s) and "
        f"stopped with {event.stop_reason!r}")
    assert event.costs["model_calls"] == allowed


def test_a_group_holding_a_passage_that_could_not_be_used_is_not_shown(tmp_path, monkeypatch):
    rig = _rig(tmp_path, monkeypatch, {
        "a.md": "the team reviews the change before it ships 1\n",
        "b.md": "the team reviews the change before it ships 2\n",
        "c.md": "the team reviews the change before it ships 3\n"})
    (rig.folder / "c.md").write_text("an unrelated line written after the folder was indexed\n", encoding="utf-8")
    response = rig.search("team reviews change ships", top_k=2)
    items = response.payload["items"]
    assert len(items) == 2 and {i["path"].rsplit("/", 1)[-1] for i in items} == {"a.md", "b.md"}, items
    assert response.denied, "c.md was not seen as changed: the test shows nothing"
    assert response.payload.get("groups", []) == [], (
        "with no model, the search now shows a group the release left out because one of its passages could not be "
        f"used: {response.payload.get('groups')} / cautions {response.payload.get('cautions')}")


def test_control_with_every_passage_usable_the_group_is_shown(tmp_path, monkeypatch):
    rig = _rig(tmp_path, monkeypatch, {
        "a.md": "the team reviews the change before it ships 1\n",
        "b.md": "the team reviews the change before it ships 2\n"})
    response = rig.search("team reviews change ships", top_k=2)
    assert len(response.payload["items"]) == 2
    assert len(response.payload.get("groups", [])) == 1
