# SPDX-License-Identifier: Apache-2.0
"""A call's checked home owns both the dead-owner sweep and scratch allocation."""
from __future__ import annotations

import builtins
import json
import os
from pathlib import Path
import stat

import pytest

DOORS = ["python", "mcp"]
ENTRIES = [*DOORS, "doctor"]
LEDGER = '{"kind":"probe","body":{}}\n'


@pytest.fixture
def home(monkeypatch, tmp_path):
    from g6.core import llm, registry
    from g6.mcp import catalogue

    monkeypatch.setattr(llm, "provider_from_env", lambda: llm.NoModel())
    monkeypatch.setattr(registry, "_NOT_COMPONENTS", registry._NOT_COMPONENTS - {"research"})
    monkeypatch.setattr(registry, "_REGISTRY", None)
    shipped = catalogue.shipped
    monkeypatch.setattr(catalogue, "shipped", lambda: {**shipped(), "research": "g6.research"})
    result = tmp_path / "home"
    result.mkdir()
    monkeypatch.setenv("G6_HOME", str(result))
    # Load entries before instrumenting native I/O; imports are not home I/O.
    invoke("python", "ops")
    invoke("mcp", "ops")
    invoke("doctor")
    return result


def invoke(entry, op="echa_verify_ledger", params=None):
    if entry == "doctor":
        from g6.cli.doctor import _research_cleanup
        return _research_cleanup()
    if params is None:
        params = {"ledger_jsonl": LEDGER} if op == "echa_verify_ledger" else {}
    if entry == "mcp":
        from g6.mcp import invoke_reply
        return invoke_reply("research", op, json.dumps(params))
    import g6
    return g6.invoke("research", op, params)


def assert_storage_refused(entry, reply):
    code = "G6_E_RESEARCH_INPUT_INVALID"
    prefix = "research scratch storage refused:"
    if entry == "doctor":
        assert reply.status == "fail"
        assert reply.detail.startswith(f"{code}: {prefix}")
    else:
        assert not reply["ok"], reply
        for part in (reply, reply["result"]):
            assert part["completion_state"] == "blocked-escalated"
            assert part["warning_card"]["code"] == code
            assert part["warning_card"]["message"].startswith(prefix)


@pytest.mark.parametrize("entry", ENTRIES)
@pytest.mark.parametrize("op,params", [
    ("help", {}), ("ops", {}), ("echa_example", {}),
    ("echa_verify_ledger", {"ledger_jsonl": LEDGER}),
    ("echa_evaluate_claims", {"ledger_jsonl": LEDGER}),
    ("echa_certificate_view", {"ledger_jsonl": LEDGER, "certificate": {}, "artifact_sha256": "a" * 64}),
    ("echa_verify_ledger", {"ledger_jsonl": []}),
    ("help", {"ledger_jsonl": []}),
    ("unknown", {}), ("echa_verify_ledger", {"extra": True}),
])
def test_one_lookup_and_native_home_inspection(home, monkeypatch, entry, op, params):
    """A separate sweep lookup or gate repeats the observable home inspection."""
    from g6.core import storage

    lookups, inspected, roots = [], [], []
    lstat, contained = os.lstat, storage.contained

    def lookup():
        lookups.append(True)
        return home

    def inspect(path, *args, **kwargs):
        # The home gate uses the plain spelling; storage's later containment
        # checks use the verbatim spelling on Windows.
        if os.fspath(path) == str(home):
            inspected.append(True)
        return lstat(path, *args, **kwargs)

    def contain(root, *args, **kwargs):
        roots.append(root)
        return contained(root, *args, **kwargs)

    with monkeypatch.context() as watch:
        watch.setattr(storage, "g6_home", lookup)
        watch.setattr(storage, "contained", contain)
        watch.setattr(os, "lstat", inspect)
        reply = invoke(entry, op, params)
    # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): only ledger calls and doctor look up, inspect and contain a home.
    if entry != "doctor" and op in {"help", "ops", "echa_example", "unknown"}:
        assert lookups == []
        assert inspected == []
        assert roots == []
    else:
        assert lookups == [True], "a call must use one home lookup, including its sweep"
        assert inspected == [True], "a call must pass the native home gate once"
        assert roots == [home] and roots[0] is home, "containment must use the checked home object once"
    if entry == "doctor":
        assert reply.status == "ok"
    else:
        assert "warning_card" in reply
        # LEAD NOTE 2026-12-10 (rescomp-fu3 mapping): retain successful non-ledger answers and typed invalid/unknown refusals.
        if op in {"help", "ops", "echa_example", "unknown"}:
            if op == "unknown" or params:
                assert not reply["ok"]
                assert reply["warning_card"]["code"] == "G6_E_INPUT_VALIDATION"
            else:
                assert reply["ok"]


@pytest.mark.parametrize("entry", ENTRIES)
def test_refused_reparse_is_inspected_once(home, monkeypatch, entry):
    """The sweep must not repeat a refused gate or follow its remote target."""
    lstat, readlink = os.lstat, os.readlink
    inspected, resolved, scans = [], [], []

    def linked(path, *args, **kwargs):
        if Path(path) == home:
            inspected.append("lstat")
            return os.stat_result((stat.S_IFLNK | 0o777, 0, 0, 1, 0, 0, 0, 0, 0, 0))
        return lstat(path, *args, **kwargs)

    def target(path, *args, **kwargs):
        if Path(path) == home:
            inspected.append("readlink")
            return r"\\example.invalid\share\state"
        return readlink(path, *args, **kwargs)

    def resolve(*args, **kwargs):
        resolved.append(True)
        raise AssertionError("a refused home reached resolution")

    def scan(*args, **kwargs):
        scans.append(True)
        raise AssertionError("a refused home reached the sweep")

    with monkeypatch.context() as native:
        native.setattr(os, "lstat", linked)
        native.setattr(os, "readlink", target)
        native.setattr(Path, "resolve", resolve)
        native.setattr(Path, "iterdir", scan)
        reply = invoke(entry)
    assert inspected == ["lstat", "readlink"]
    assert resolved == scans == []
    assert_storage_refused(entry, reply)
    assert "example.invalid" not in str(reply)


@pytest.mark.parametrize("entry", ENTRIES)
@pytest.mark.parametrize("source", ["lookup", "environment", "default-home"])
@pytest.mark.parametrize("raw", ["~", "relative-state", "", r"\\example.invalid\share\state",
                                 r"\\?\UNC\example.invalid\share\state", r"\\.\pipe\state"])
def test_refused_home_never_sweeps_or_calls_native(home, monkeypatch, entry, source, raw):
    """The old probe bypasses the lookup and expands '~' on lookup refusal."""
    from g6.core import storage
    from g6.research import component

    if source == "environment" and not raw:
        pytest.skip("empty environment selects default home, covered separately")
    monkeypatch.setenv("G6_HOME", raw if source == "environment" else "")
    if source == "lookup":
        monkeypatch.setattr(storage, "g6_home", lambda: Path(raw))
    elif source == "default-home":
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path(raw)))
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(True)
        raise AssertionError("refused home reached native I/O or the sweep")

    with monkeypatch.context() as native:
        native.setattr(Path, "resolve", forbidden)
        native.setattr(Path, "iterdir", forbidden)
        native.setattr(builtins, "open", forbidden)
        native.setattr(os.path, "expanduser", forbidden)
        for name in ("stat", "lstat", "open", "readlink", "mkdir", "scandir"):
            native.setattr(os, name, forbidden)
        native.setattr(component, "_process_start", forbidden)
        reply = invoke(entry)
    assert calls == [], "refused home reached native I/O or the sweep"
    assert_storage_refused(entry, reply)
    assert "example.invalid" not in str(reply)


@pytest.mark.parametrize("entry", ENTRIES)
def test_sweep_uses_lookup_home_instead_of_environment(home, monkeypatch, entry):
    """The environment home must retain its run while the lookup home is swept."""
    from g6.core import storage
    from g6.research import component

    selected = home.parent / "selected"
    name = "4242-100-" + "a" * 32
    runs = []
    for root in (home, selected):
        run = root / "research" / "scratch" / name
        run.mkdir(parents=True)
        (run / "ledger.jsonl").write_text(LEDGER, encoding="utf-8")
        runs.append(run)
    process_start, opened = component._process_start, builtins.open
    allocations = []

    def allocate(path, *args, **kwargs):
        if args and args[0] == "x" and Path(path).name == "ledger.jsonl":
            allocations.append(Path(path).parent.parent)
        return opened(path, *args, **kwargs)

    monkeypatch.setattr(storage, "g6_home", lambda: selected)
    monkeypatch.setattr(component, "_process_start", lambda pid: None if pid == 4242 else process_start(pid))
    with monkeypatch.context() as native:
        native.setattr(builtins, "open", allocate)
        reply = invoke(entry)
    assert runs[0].is_dir(), "the sweep touched the environment home instead of the checked home"
    assert not runs[1].exists(), "the sweep ignored the checked home"
    assert allocations == ([] if entry == "doctor" else [selected / "research" / "scratch"])
    if entry == "doctor":
        assert reply.status == "warn"
    else:
        assert "result" in reply
