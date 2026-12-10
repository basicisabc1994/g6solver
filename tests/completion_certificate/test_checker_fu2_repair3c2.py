"""Isolation refusals carry counts, never private folder text, across both APIs."""
from __future__ import annotations

from contextlib import nullcontext
import json

import pytest

from g6.completion_certificate import checker, generator
from g6.core import confine
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.lean import check_proof, runner
from g6.lean.envelope import Refusal
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini


FOLDERS = ["Example Space", "Example - Storage", "Example'Quote", "Ex\u00e9mple"]


def refusal_setup(tmp_path, monkeypatch, folder, count):
    # The OS boundary is deliberately unavailable. Keep its full Plan shape,
    # but never require grants, a container or an installed toolchain here.
    roots = [tmp_path / f"runtime{i}" for i in range(2)]
    for root in roots:
        root.mkdir()
    run_roots = iter(roots)
    program = tmp_path / folder / ".elan" / "toolchains" / "fixture" / "bin" / "lean.exe"
    program.parent.mkdir(parents=True)
    program.write_bytes(b"version-only fixture")
    reads = tuple(str(program.parent / f"read{i}") for i in range(count))
    monkeypatch.setattr(confine, "run_folder", lambda **kwargs: nullcontext(str(next(run_roots))))
    monkeypatch.setattr(confine, "program_paths", lambda *args: reads)
    monkeypatch.setattr(confine, "required", lambda: True)
    monkeypatch.setattr(confine, "plan", lambda confinement: confine.Plan(
        None, "unavailable: cannot read " + ", ".join(reads), confinement))

    def version_only(argv, *args):
        assert argv == [str(program), "--version"], "a refused plan must never execute Lean source"
        return 0, "Lean (version 4.32.0, x86_64-w64-windows-gnu, commit 0123456789abcdef, Release)"

    monkeypatch.setattr(runner, "_execute", version_only)
    return str(program)


def assert_private_detail(detail, folder, count):
    words = [word for word in folder.replace("'", " ").split() if any(char.isalpha() for char in word)]
    for fragment in (folder, *words, ".elan", "toolchains", "fixture", "read0"):
        assert fragment not in detail, "isolation detail exposed a private folder fragment"
        assert json.dumps(fragment, ensure_ascii=True)[1:-1] not in detail
    assert ISOLATION_UNAVAILABLE in detail
    assert f"{count} read-only folders requested" in detail
    assert len(detail) <= 400


@pytest.mark.parametrize("folder", FOLDERS)
@pytest.mark.parametrize("count", [1, 3])
def test_product_isolation_refusal_is_path_free(folder, count, tmp_path, monkeypatch):
    # Returning confine's joined message or inferring its count from tokens
    # must fail on this product path (no checker execute override).
    program = refusal_setup(tmp_path, monkeypatch, folder, count)
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=program)
    assert (result["verdict"], result["reason_code"]) == ("refused", ISOLATION_UNAVAILABLE)
    assert_private_detail(result["detail"], folder, count)


@pytest.mark.parametrize("folder", FOLDERS)
@pytest.mark.parametrize("certificate", [False, True], ids=["ordinary", "certificate"])
def test_runner_isolation_refusal_is_path_free(folder, certificate, tmp_path, monkeypatch):
    program = refusal_setup(tmp_path, monkeypatch, folder, 3)
    with pytest.raises(Refusal) as caught:
        if certificate:
            runner.run_certificate(program, "example : True := by trivial\n", "{}")
        else:
            runner.run(program, ["--json", "Proof.lean"], file_text="example : True := by trivial\n",
                       seconds=1, memory_mb=256, cap=1024, record={})
    assert caught.value.code == ISOLATION_UNAVAILABLE
    assert_private_detail(caught.value.reason, folder, 3)


def test_labelled_proof_isolation_refusal_remains_a_result(tmp_path, monkeypatch):
    program = refusal_setup(tmp_path, monkeypatch, FOLDERS[0], 3)
    monkeypatch.setenv("G6_LEAN", program)
    result = check_proof("theorem goal : True := by trivial\n", "goal")
    assert result.code == ISOLATION_UNAVAILABLE
    assert result.completion_state == "blocked-escalated"
    assert_private_detail(result.reason, FOLDERS[0], 3)


def test_checker_ignores_unstructured_isolation_reason(tmp_path, monkeypatch):
    program = refusal_setup(tmp_path, monkeypatch, FOLDERS[0], 1)

    def legacy_refusal(*args):
        raise Refusal(ISOLATION_UNAVAILABLE, "unavailable: " + " ".join(FOLDERS))

    monkeypatch.setattr(runner, "run_certificate", legacy_refusal)
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=program)
    assert result["reason_code"] == ISOLATION_UNAVAILABLE
    assert "folder count unavailable" in result["detail"]
    for folder in FOLDERS:
        assert folder not in result["detail"]


def test_count_is_not_inferred_from_refusal_text(tmp_path, monkeypatch):
    program = refusal_setup(tmp_path, monkeypatch, FOLDERS[0], 3)
    # The structured plan requests three folders even when its prose mentions
    # none. Counting separators or path-like words would report the wrong count.
    monkeypatch.setattr(confine, "plan", lambda confinement: confine.Plan(None, "unavailable", confinement))
    with pytest.raises(Refusal) as caught:
        runner.run_certificate(program, "example : True := by trivial\n", "{}")
    assert_private_detail(caught.value.reason, FOLDERS[0], 3)
