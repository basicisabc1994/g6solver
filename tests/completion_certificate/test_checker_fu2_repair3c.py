"""Correction controls: Prelude aliases stay usable; world changes stay refused."""
from __future__ import annotations

import json
import re

import pytest

from g6.completion_certificate import checker, generator
from g6.lean import check_proof, lean_version, runner
from g6.lean.envelope import INSTALL_LEAN, LEAN_MISSING, Refusal
from tests.completion_certificate.test_checker import direct
from tests.completion_certificate.test_checker_fu2_repair1 import (
    ESCAPES, test_clean_structural_comparison_uses_prelude_alias as shadow_case,
    test_grammar_and_environment_diff_refuse_escape as escape_case,
)
from tests.completion_certificate import test_checker_fu2_repair3 as repair3
from tests.completion_certificate.test_checker_fu_repair3 import NONCE, document, mini

real_lean = repair3.real_lean


@pytest.mark.parametrize("claim", [
    "decide (1 = 2) = Bool.false",
    "true = Bool.true",
    "not Bool.false = Bool.true",
    "max 1 2 = 2",
])
def test_honest_prelude_alias_is_accepted(claim, real_lean, tmp_path):
    # Removing clean alias resolution or treating an imported alias as a world
    # declaration must fail this product-path acceptance control.
    spec = mini()
    spec["obligations"][0]["claim"] = claim
    spec["models"][0].update(type=claim, proof="by rfl\n")
    raw = generator.generate(spec, NONCE)
    result = checker.check_certificate(raw, document(spec, raw), spec=spec,
                                       lean=real_lean, execute=direct(tmp_path))
    assert result["verdict"] == "accepted", result


def test_world_alias_is_refused_with_other_boundary_disabled(real_lean, tmp_path):
    # Reuse the original :131 node without restating any assertion or attack.
    shadow_case(real_lean, tmp_path)


@pytest.mark.parametrize("fragment", ESCAPES)
def test_existing_escape_is_refused(fragment, real_lean, tmp_path, monkeypatch):
    # Existing export, open/export, root/namespace, notation and macro nodes
    # require G6_E_CERTIFICATE_LAYOUT from the independent environment boundary.
    escape_case(fragment, real_lean, tmp_path, monkeypatch)


@pytest.mark.parametrize("missing", [
    r"Q:\Example Folder\bin\lean.exe",
    r"\\example\Example Folder\bin\lean.exe",
    "/example/Example Folder/bin/lean",
    "~/Example Folder/bin/lean",
])
def test_missing_lean_names_setting_and_guidance_without_paths(missing, monkeypatch):
    # Echoing even a JSON-escaped setting value must fail across all path forms.
    monkeypatch.setenv("G6_LEAN", missing)
    with pytest.raises(Refusal) as caught:
        runner.find_lean()
    assert caught.value.code == LEAN_MISSING
    messages = [caught.value.reason]
    for result in (check_proof("theorem t : True := by trivial\n", "t"), lean_version()):
        assert result.code == LEAN_MISSING
        assert result.evidence[0]["external_program_ran"] is False
        messages.append(result.reason)
    for message in messages:
        assert "G6_LEAN" in message and INSTALL_LEAN in message
        assert "Example" not in message and "lean.exe" not in message
        assert missing not in message and json.dumps(missing)[1:-1] not in message
        assert not re.search(r"[A-Za-z]:[\\/]|\\\\|/(?:example|home)/|~[\\/]", message)
