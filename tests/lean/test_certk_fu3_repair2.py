# SPDX-License-Identifier: Apache-2.0
"""Fail-closed refusal fields survive every public consumer and its caps."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

import pytest

from g6.completion_certificate import checker, generator, trusted
from g6.core import confine
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.lean import proof, runner, search
from g6.lean.envelope import Refusal
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini

ENTRY = ("checker", "run", "run_certificate", "check_proof")
WITHHELD = "G6_E_DIAGNOSTIC_PATH_WITHHELD"
INTERIM = "the isolation backend is unavailable; run `g6 doctor` to see why"


@dataclass(frozen=True)
class ReasonPlan(confine.Plan):
    non_path_reason: object = None


def copies(entry, reason, tmp_path, monkeypatch):
    """Exercise actual result copies, replacing only the refused backend/version probe."""
    monkeypatch.setenv("G6_REQUIRE_ISOLATION", "1")
    monkeypatch.delenv("G6_ALLOW_UNCONFINED", raising=False)
    monkeypatch.setattr(confine, "plan", lambda c: ReasonPlan(None, "backend prose withheld", c,
                                                            non_path_reason=reason))
    program = tmp_path / "lean.cmd"
    program.write_bytes(b"never execute")
    monkeypatch.setenv("G6_LEAN", str(program))

    def version_only(argv, *args, **kwargs):
        assert argv == [str(program), "--version"]
        return 0, "Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 0, Release)"

    monkeypatch.setattr(runner, "_execute", version_only)
    if entry == "checker":
        spec = mini()
        raw = generator.generate(spec, NONCE)
        result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=str(program))
        assert result["reason_code"] == ISOLATION_UNAVAILABLE
        return [result["detail"]]
    if entry == "check_proof":
        result = proof.check_proof("theorem t : True := by trivial\n", "t").model_dump()
        assert result["code"] == ISOLATION_UNAVAILABLE
        return [result["reason"], result["warning_card"]["message"], result["evidence"][0]["reason"]]
    with pytest.raises(Refusal) as caught:
        if entry == "run":
            runner.run(str(program), ["--json", "Proof.lean"], file_text="example : True := by trivial\n",
                       seconds=1, memory_mb=256, cap=1024, record={})
        else:
            runner.run_certificate(str(program), "example : True := by trivial\n", "{}")
    assert caught.value.code == ISOLATION_UNAVAILABLE
    return [caught.value.reason, str(caught.value)]


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("path", [r"X:\synthetic-secret\bin", "/synthetic/synthetic-secret/bin",
                                  "'/synthetic/folder space/synthetic-secret/bin'"])
def test_exact_path_is_masked(entry, path, tmp_path, monkeypatch):
    for text in copies(entry, f"before {path} after", tmp_path, monkeypatch):
        if path.startswith("'"):
            assert "before <path> after" in text or "before '<path>' after" in text
        else:
            # LEAD NOTE 12-11 certk mask pins: the unquoted path consumes its field.
            assert text.endswith("before <path>")
            assert "X:" not in text and "synthetic" not in text and "bin" not in text
        assert "synthetic-secret" not in text and WITHHELD not in text


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("path", [
    r"folder:X:\synthetic-secret\bin", r"X:synthetic-secret\bin", r"\\?\X:\synthetic-secret\bin",
    r"\\.\X:\synthetic-secret\bin", r"\\host\share\folder space\synthetic-secret\bin",
    "file:///synthetic/synthetic-secret/bin", "/".join(("", "home", "synthetic-secret")),
    "/".join(("", "Users", "synthetic-secret")),
    "~synthetic-secret", r"%HOMEDRIVE%\synthetic-secret", r"%USERPROFILE%\synthetic-secret",
    r"\Users\synthetic-secret", "/".join(("", "home", "folder space", "synthetic-secret", "bin")),
    "/".join(("X:", "Users", "folder space", "synthetic-secret", "bin")),
    "\\".join(("X:", "Users", "folder space/synthetic-secret/bin")),
    "'note folder:" + "/".join(("", "home", "synthetic-secret'")), "/synthetic/folder space/synthetic-secret/bin",
])
def test_residual_root_withholds_whole_reason(entry, path, tmp_path, monkeypatch):
    # A fully recognised path may be masked; ambiguous residuals must discard ALL prose.
    for text in copies(entry, f"private-sentinel {path} private-tail", tmp_path, monkeypatch):
        assert "synthetic-secret" not in text
        if WITHHELD in text:
            assert "withheld" in text and "could not mask exactly" in text
            assert "private-sentinel" not in text and "private-tail" not in text
            assert "g6 doctor" in text
        else:
            assert "<path>" in text
        assert f"[{ISOLATION_UNAVAILABLE}]" in text and "Lean was not run" in text


@pytest.mark.parametrize("entry", ENTRY)
def test_unknown_drive_relative_path_requires_withholding(entry, tmp_path, monkeypatch):
    for text in copies(entry, r"private-sentinel X:synthetic-secret\bin private-tail", tmp_path, monkeypatch):
        assert WITHHELD in text and "g6 doctor" in text
        assert "private-sentinel" not in text and "private-tail" not in text
        assert f"[{ISOLATION_UNAVAILABLE}]" in text and "Lean was not run" in text


@pytest.mark.parametrize("entry", ENTRY)
def test_position_prefix_cannot_strip_isolation_statement(entry, tmp_path, monkeypatch):
    for text in copies(entry, "probe x:1:2:y:3:4: tail", tmp_path, monkeypatch):
        assert f"[{ISOLATION_UNAVAILABLE}]" in text and "Lean was not run" in text


def test_position_prefix_cannot_strip_any_g6_code():
    text = trusted.format_detail("compiler", "boundary", "[G6_E_SYNTHETIC] probe :1:2: tail")
    assert "G6_E_SYNTHETIC" in text and "probe" in text


@pytest.mark.parametrize("word,withheld", [("/home", True), ("/Users", True), ("/single", False)])
def test_formatter_distinguishes_user_roots_from_single_slash_words(word, withheld):
    text = trusted.format_detail("checker", "boundary", f"only {word} remains")
    if withheld:
        assert WITHHELD in text and f"only {word} remains" not in text
    else:
        assert text == "checker: `boundary`: only /single remains"


def test_search_caps_whole_characters_at_every_escape_alignment(tmp_path, monkeypatch):
    for pad in range(12):
        folder = tmp_path / str(pad)
        folder.mkdir()
        copies("run", "a" * pad + "\x01" * 120, folder, monkeypatch)
        result = search.prove("True", tactics=search.CORE_TACTICS[:1], budget=1).model_dump()
        for candidate in result["candidates"]:
            text = candidate["reason"]
            assert candidate["code"] == ISOLATION_UNAVAILABLE
            assert len(text) <= 300
            assert not re.search(r"(?<!\\)(\\\\)*\\(u[0-9a-fA-F]{0,3})?$", text)
            assert "\x01" in json.loads('"' + text + '"')


@pytest.mark.parametrize("entry", ENTRY)
@pytest.mark.parametrize("method", ["__bool__", "__len__"])
@pytest.mark.parametrize("error", [ValueError, KeyboardInterrupt, SystemExit, GeneratorExit, BaseException])
def test_reason_evaluation_failure_or_stop(entry, method, error, tmp_path, monkeypatch):
    stop = error("synthetic diagnostic evaluation failed")

    def fail(self):
        raise stop

    reason = type("RaisingReason", (str,), {method: fail})("backend off")
    if error is ValueError:
        for text in copies(entry, reason, tmp_path, monkeypatch):
            assert INTERIM in text and "synthetic diagnostic evaluation failed" not in text
    else:
        with pytest.raises(error) as caught:
            copies(entry, reason, tmp_path, monkeypatch)
        assert caught.value is stop
        assert not confine._MADE
