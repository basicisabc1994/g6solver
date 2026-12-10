"""A refusal keeps a structured backend explanation while withholding folders."""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from g6.completion_certificate import checker, generator
from g6.core import confine
from g6.core.errors import ISOLATION_UNAVAILABLE
from g6.lean import runner
from g6.lean.envelope import Refusal
from tests.completion_certificate.test_checker_fu2_repair3c2 import (
    FOLDERS, assert_private_detail, refusal_setup,
)
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini


OFF = "unavailable: switched off by this test"


@dataclass(frozen=True)
class DiagnosticPlan(confine.Plan):
    # Proposed bound producer contract; no inference from the joined prose.
    non_path_reason: str | None = None


def setup_refusal(tmp_path, monkeypatch, folder, structured):
    program = refusal_setup(tmp_path, monkeypatch, folder, 3)
    if structured:
        def plan(confinement):
            return DiagnosticPlan(None, OFF + "; cannot read " + ", ".join(confinement.read_only),
                                  confinement, non_path_reason=OFF)
        monkeypatch.setattr(confine, "plan", plan)
    else:
        # Preserve the real selection-to-Plan boundary used by the two core nodes.
        monkeypatch.setattr(confine, "_select", lambda: (None, OFF))
        def selection_plan(confinement):
            selected = confine._plan(confinement, None)
            return DiagnosticPlan(selected.backend, OFF, selected.confinement, non_path_reason=OFF)
        monkeypatch.setattr(confine, "plan", selection_plan)
    return program


def assert_detail(detail, folder):
    assert OFF in detail, "backend non-path explanation was discarded"
    assert_private_detail(detail, folder, 3)
    assert ISOLATION_UNAVAILABLE in detail


@pytest.mark.parametrize("folder", FOLDERS)
@pytest.mark.parametrize("structured", [False, True], ids=["selection", "joined-with-metadata"])
def test_product_keeps_backend_reason_without_folder_text(folder, structured, tmp_path, monkeypatch):
    program = setup_refusal(tmp_path, monkeypatch, folder, structured)
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=program)
    assert (result["verdict"], result["reason_code"]) == ("refused", ISOLATION_UNAVAILABLE)
    assert_detail(result["detail"], folder)


@pytest.mark.parametrize("folder", FOLDERS)
@pytest.mark.parametrize("structured", [False, True], ids=["selection", "joined-with-metadata"])
@pytest.mark.parametrize("certificate", [False, True], ids=["ordinary", "certificate"])
def test_runner_keeps_backend_reason_without_folder_text(folder, structured, certificate, tmp_path, monkeypatch):
    program = setup_refusal(tmp_path, monkeypatch, folder, structured)
    with pytest.raises(Refusal) as caught:
        if certificate:
            runner.run_certificate(program, "example : True := by trivial\n", "{}")
        else:
            runner.run(program, ["--json", "Proof.lean"], file_text="example : True := by trivial\n",
                       seconds=1, memory_mb=256, cap=1024, record={})
    assert caught.value.code == ISOLATION_UNAVAILABLE
    assert_detail(caught.value.reason, folder)


DOCTOR = "the isolation backend is unavailable; run `g6 doctor` to see why"


def assert_absent_detail(detail, folder):
    assert DOCTOR in detail
    assert "Lean was not run" in detail
    assert "unavailable: cannot read" not in detail
    assert_private_detail(detail, folder, 3)


@pytest.mark.parametrize("folder", FOLDERS)
def test_product_without_backend_reason_gives_doctor_guidance(folder, tmp_path, monkeypatch):
    program = refusal_setup(tmp_path, monkeypatch, folder, 3)
    spec = mini()
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec, lean=program)
    assert (result["verdict"], result["reason_code"]) == ("refused", ISOLATION_UNAVAILABLE)
    assert_absent_detail(result["detail"], folder)


@pytest.mark.parametrize("folder", FOLDERS)
@pytest.mark.parametrize("certificate", [False, True], ids=["ordinary", "certificate"])
def test_runner_without_backend_reason_gives_doctor_guidance(folder, certificate, tmp_path, monkeypatch):
    program = refusal_setup(tmp_path, monkeypatch, folder, 3)
    with pytest.raises(Refusal) as caught:
        if certificate:
            runner.run_certificate(program, "example : True := by trivial\n", "{}")
        else:
            runner.run(program, ["--json", "Proof.lean"], file_text="example : True := by trivial\n",
                       seconds=1, memory_mb=256, cap=1024, record={})
    assert caught.value.code == ISOLATION_UNAVAILABLE
    assert_absent_detail(caught.value.reason, folder)
