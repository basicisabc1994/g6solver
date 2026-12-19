# SPDX-License-Identifier: Apache-2.0
"""Isolation diagnostics are safe before reaching runners and result copies."""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from g6.completion_certificate import checker, generator
from g6.core import confine
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.lean import runner
from g6.lean.envelope import Refusal, labelled
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini

ENTRY = ("checker", "run", "run_certificate")
INTERIM = "the isolation backend is unavailable; run `g6 doctor` to see why"
ABSENT = object()


@dataclass(frozen=True)
class ReasonPlan(confine.Plan):
    non_path_reason: object = None


def refuse(entry, tmp_path, monkeypatch, value=ABSENT, error=None, copies=None):
    """Use real refusal entry points; no executable is ever started."""
    if copies is None:
        copies = []

    class RaisingPlan(confine.Plan):
        def __getattribute__(self, name):
            if name == "non_path_reason":
                if isinstance(error, BaseException):
                    raise error
                raise error("synthetic backend probe failed")
            return super().__getattribute__(name)

    def plan(confinement):
        if error is not None:
            return RaisingPlan(None, "backend prose withheld", confinement)
        if value is ABSENT:
            # A stand-in with no attribute works before and after Plan issuance.
            class AbsentPlan(confine.Plan):
                def __getattribute__(self, name):
                    if name == "non_path_reason":
                        raise AttributeError(name)
                    return super().__getattribute__(name)
            return AbsentPlan(None, "backend prose withheld", confinement)
        return ReasonPlan(None, "backend prose withheld", confinement, non_path_reason=value)

    monkeypatch.setenv("G6_REQUIRE_ISOLATION", "1")
    monkeypatch.delenv("G6_ALLOW_UNCONFINED", raising=False)
    monkeypatch.setattr(confine, "plan", plan)
    program = tmp_path / "lean.cmd"
    program.write_bytes(b"version-only fixture")

    def version_only(argv, *args, **kwargs):
        assert argv == [str(program), "--version"], "a refused plan must not execute source"
        return 0, "Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 0, Release)"

    monkeypatch.setattr(runner, "_execute", version_only)
    if entry == "checker":
        spec = mini()
        raw = generator.generate(spec, NONCE)
        result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=str(program))
        assert result["reason_code"] == ISOLATION_UNAVAILABLE
        copies.append(result["detail"])
        return copies

    def work(state):
        try:
            if entry == "run":
                runner.run(str(program), ["--json", "Proof.lean"], file_text="example : True := by trivial\n",
                           seconds=1, memory_mb=256, cap=1024, record={})
            else:
                runner.run_certificate(str(program), "example : True := by trivial\n", "{}")
        except Refusal as refusal:
            assert refusal.code == ISOLATION_UNAVAILABLE
            copies.append(refusal.reason)
            raise
        pytest.fail("required isolation must refuse before execution")

    result = labelled("check_proof", work, "", "").model_dump()
    assert result["code"] == ISOLATION_UNAVAILABLE
    copies += [result["reason"], result["warning_card"]["message"], result["evidence"][0]["reason"]]
    assert len(set(copies)) == 1
    return copies


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("reason", [
    r"cannot read X:\fixture-secret\bin",
    "cannot read /synthetic/fixture-secret/bin",
    r'cannot read "X:\Fixture Space\fixture-secret\bin"',
    r"cannot read X:\Fixture Space\fixture-secret\bin or /synthetic/fixture-secret/bin",
    r"X:\Fixture Space\fixture-secret\Proof.lean:3:7: error",
], ids=["drive", "posix", "quoted-space", "unquoted-space", "lean-position"])
def test_present_reason_masks_paths_in_every_copy(entry, reason, tmp_path, monkeypatch):
    for text in refuse(entry, tmp_path, monkeypatch, reason):
        assert "fixture-secret" not in text
        assert "Fixture Space" not in text
        assert "<path>" in text
        assert "Lean was not run" in text
        if reason.endswith(": error"):
            assert "error" in text and ":3:7:" not in text
        else:
            assert "cannot read" in text
        if " or " in reason:
            # LEAD NOTE 12-11 certk mask pins: the unquoted path consumes its field.
            assert text.endswith("cannot read <path>")
            assert "X:" not in text and "synthetic" not in text and "bin" not in text
        assert len(text) <= 400


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("reason,escaped", [
    ("backend off\x1b[31m red\r\nforged line\x00", r"\u001b[31m red\r\nforged line\u0000"),
    ("backend off\x01\x1f\x7f\x80\x9f", r"\u0001\u001f\u007f\u0080\u009f"),
], ids=["esc-cr-lf-nul", "c0-c1"])
def test_present_reason_escapes_controls_in_every_copy(entry, reason, escaped, tmp_path, monkeypatch):
    for text in refuse(entry, tmp_path, monkeypatch, reason):
        assert escaped in text
        assert not any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in text)
        assert len(text) <= 400


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("error", [AttributeError, ValueError, RuntimeError, OSError, BaseException])
def test_raising_attribute_keeps_code_and_interim(entry, error, tmp_path, monkeypatch):
    if error is BaseException:
        # Lead note: the diagnostic catches Exception only, so a plain BaseException
        # is not turned into the interim reply; it propagates unchanged, with no copy.
        stop = BaseException("synthetic backend probe stopped")
        recorded = []
        with pytest.raises(BaseException) as raised:
            refuse(entry, tmp_path, monkeypatch, error=stop, copies=recorded)
        assert raised.value is stop
        assert recorded == []
        return
    for text in refuse(entry, tmp_path, monkeypatch, error=error):
        assert INTERIM in text
        assert "synthetic backend probe" not in text


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("error", [KeyboardInterrupt, SystemExit])
def test_stop_attribute_propagates_without_reply(entry, error, tmp_path, monkeypatch):
    stop = error("synthetic backend probe stopped")
    recorded, returned = [], []
    with pytest.raises(error) as raised:
        returned.append(refuse(entry, tmp_path, monkeypatch, error=stop, copies=recorded))
    assert raised.value is stop
    assert recorded == []
    assert returned == []


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("value", [ABSENT, None, "", 7, b"bytes", ["reason"]],
                         ids=["absent", "none", "empty", "integer", "bytes", "list"])
def test_absent_or_non_string_reason_keeps_interim(entry, value, tmp_path, monkeypatch):
    for text in refuse(entry, tmp_path, monkeypatch, value):
        assert INTERIM in text
        assert "backend prose withheld" not in text


@pytest.mark.parametrize("entry", ENTRY)
def test_escaped_reason_keeps_cap_without_partial_escape(entry, tmp_path, monkeypatch):
    for text in refuse(entry, tmp_path, monkeypatch, "\x01" * 5000):
        assert len(text) <= 400
        tail = text.split("Lean was not run. ", 1)[1]
        assert tail and tail.replace(r"\u0001", "") == ""
