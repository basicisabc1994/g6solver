# SPDX-License-Identifier: Apache-2.0
"""Only ledger calls own scratch, while dispatch keeps its one-argument contract."""
from __future__ import annotations

import builtins
import json
import os
from pathlib import Path

import pytest

DOORS = ["python", "mcp"]
CERTIFICATE = {"artifact_sha": "a" * 64, "mission_sha": "b" * 64, "standard_sha": "c" * 64,
               "checks": [], "gaps": [], "receipts": [], "predicates": [],
               "state": "qualified-draft", "unresolved": []}
NONLEDGER = [
    ("ops", {}), ("help", {}), ("echa_example", {}),
    ("echa_certificate_view", {"certificate": CERTIFICATE, "artifact_sha256": "a" * 64}),
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): the coding fixture has the successful mission outcome this row asserts.
    ("mission_validate", {"fixture": "coding"}),
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): the coding fixture has the successful mission outcome this row asserts.
    ("mission_replay", {"fixture": "coding"}),
    ("ahi_validate_locally", {}),
    ("help", {"ledger_jsonl": []}), ("ops", {"ledger_jsonl": []}),
    ("mission_validate", {"fixture": []}),
    ("echa_certificate_view", {"certificate": []}), ("unknown", {}),
]
LEDGER_OPS = ["echa_verify_ledger", "echa_evaluate_claims", "echa_certificate_view"]


@pytest.fixture
def home(monkeypatch, tmp_path):
    from g6.core import llm, registry
    from g6.mcp import catalogue

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("G6_HOME", str(folder))
    return folder


def invoke(door, op, params=None):
    params = {} if params is None else params
    if door == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("op,params", NONLEDGER)
@pytest.mark.parametrize("refusal", ["lookup", "environment"])
def test_nonledger_never_looks_up_home_or_sweeps(home, monkeypatch, door, op, params, refusal):
    """Unconditional scratch setup must not refuse or sweep an in-memory call."""
    from g6.core import storage
    from g6.research import component

    lookups, sweeps = [], []

    def refused():
        lookups.append(True)
        raise storage.PathRefused("home unavailable")

    def sweep(folder):
        sweeps.append(folder)
        return 0, 0

    monkeypatch.setattr(storage, "g6_home", refused)
    monkeypatch.setattr(component, "_sweep_research_scratch", sweep)
    if refusal == "environment":
        monkeypatch.setenv("G6_HOME", "~")
    reply = invoke(door, op, params)
    assert lookups == [], "non-ledger calls must never look up the home"
    assert sweeps == [], "non-ledger calls must never sweep"
    assert not reply["warning_card"]["message"].startswith("research scratch storage refused:")
    if op in {"ops", "help", "echa_example", "mission_validate", "mission_replay", "echa_certificate_view"} and not any(
        isinstance(value, list) for value in params.values()
    ):
        assert reply["ok"], reply


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("op", LEDGER_OPS)
def test_ledger_uses_one_lookup_gate_and_sweep(home, monkeypatch, door, op):
    """Sweep and allocation must reuse the lookup-selected, once-gated folder."""
    from g6.core import storage
    from g6.research import component

    ledger = invoke(door, "echa_example")["result"]["ledger_jsonl"]
    selected = home.parent / "selected"
    selected.mkdir()
    lookups, inspected, roots, folders, sweeps, allocations = [], [], [], [], [], []
    lstat, contained, sweep, opened = os.lstat, storage.contained, component._sweep_research_scratch, builtins.open

    def lookup():
        lookups.append(True)
        return selected

    def inspect(path, *args, **kwargs):
        if os.fspath(path) == str(selected):
            inspected.append(True)
        return lstat(path, *args, **kwargs)

    def contain(root, *args, **kwargs):
        roots.append(root)
        folder = contained(root, *args, **kwargs)
        folders.append(folder)
        return folder

    def swept(folder):
        sweeps.append(folder)
        return sweep(folder)

    def allocate(path, *args, **kwargs):
        if args and args[0] == "x" and Path(path).name == "ledger.jsonl":
            allocations.append(Path(path).parent.parent)
        return opened(path, *args, **kwargs)

    monkeypatch.setattr(storage, "g6_home", lookup)
    monkeypatch.setattr(storage, "contained", contain)
    monkeypatch.setattr(os, "lstat", inspect)
    monkeypatch.setattr(component, "_sweep_research_scratch", swept)
    monkeypatch.setattr(builtins, "open", allocate)
    params = {"ledger_jsonl": ledger}
    if op == "echa_certificate_view":
        params.update(certificate=CERTIFICATE, artifact_sha256="a" * 64)
    reply = invoke(door, op, params)
    assert reply["ok"], reply
    assert lookups == [True]
    assert inspected == [True], "the native home gate must run once"
    assert len(roots) == 1 and roots[0] is selected
    assert len(folders) == len(sweeps) == 1 and sweeps[0] is folders[0]
    assert allocations == [selected / "research" / "scratch"]
    assert not list((selected / "research" / "scratch").iterdir())
    assert not (home / "research").exists()


@pytest.mark.parametrize("door", DOORS)
@pytest.mark.parametrize("op", LEDGER_OPS)
def test_one_argument_dispatch_preserves_oserror(home, monkeypatch, door, op):
    """Adding a folder keyword must not replace the dispatch defect with TypeError."""
    from g6.research import component

    seen = []
    defect = OSError("dispatch defect")

    def dispatch(data):
        seen.append(data.op)
        raise defect

    monkeypatch.setitem(component._RUN, op, dispatch)
    params = {"ledger_jsonl": "bad", "certificate": CERTIFICATE, "artifact_sha256": "a" * 64}
    if door == "python":
        with pytest.raises(OSError) as caught:
            invoke(door, op, params)
        assert caught.value is defect
    else:
        reply = invoke(door, op, params)
        assert reply["warning_card"]["code"] == "G6_E_INVOKE_FAILED", reply
    assert seen == [op]


@pytest.mark.parametrize("door", DOORS)
def test_dispatch_stop_does_not_retain_checked_folder(home, monkeypatch, door):
    """A stopped call must not lend its checked home to a later direct allocation."""
    from g6.core import storage
    from g6.research import component

    stop = KeyboardInterrupt("dispatch stopped")

    def dispatch(data):
        raise stop

    with monkeypatch.context() as fault:
        fault.setitem(component._RUN, "echa_verify_ledger", dispatch)
        with pytest.raises(KeyboardInterrupt) as caught:
            invoke(door, "echa_verify_ledger", {"ledger_jsonl": "bad"})
        assert caught.value is stop

    def refused():
        raise storage.PathRefused("home unavailable")

    monkeypatch.setattr(storage, "g6_home", refused)
    with pytest.raises(storage.PathRefused, match="home unavailable"):
        with component._ledger_file("bad"):
            pytest.fail("a stopped call retained its checked folder")
