# SPDX-License-Identifier: Apache-2.0
"""The versioned storage policy (design 17.3): finite retention for everything the workflow record stores, published
before collection is enabled, and a switch that is on by default (owner ruling, 2026-11-25) and off when the person
sets it off."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import g6.harness.workflow
from g6.harness.workflow import policy

_PACKAGE = Path(g6.harness.workflow.__file__).parent
_DOC = Path(__file__).resolve().parents[2] / "docs" / "product_global_specs" / "workflow_storage_policy.md"
_FILE_NAME = re.compile(r"(\.(jsonl|json|head|lock|part|tmp|new)|RECORD\.md)\Z")    # RECORD.md: the readable export (rc030-card)


def test_session_cleanup_rule_has_a_new_policy_revision():
    # v7 (0.5.1): the approval locators are a stored kind of the record
    assert policy.POLICY_VERSION == "workflow-storage.v7"
    assert policy.SESSION_DELETION == "unreferenced_after_task_or_run_deletion"


def test_locators_are_a_stored_kind_with_the_sessions_period():
    assert policy.RETENTION_DAYS["locators"] == policy.RETENTION_DAYS["sessions"] == 180
    assert policy.FILES[policy.RECEIPT_LOCATOR] == policy.FILES[policy.SESSION_LOCATOR] == "locators"
    assert policy.DELETION[policy.RECEIPT_LOCATOR] == policy.DELETION[policy.SESSION_LOCATOR] == "bindings"
    assert policy.LOCATOR_FOLDER == ("improvement", "record_approvals")
    assert policy.locator(policy.RECEIPT_LOCATOR, "a" * 64) == "a" * 64 + policy.LOCATOR_SUFFIX
    assert policy.locator(policy.SESSION_LOCATOR, "b" * 64) == "session-" + "b" * 64 + policy.LOCATOR_SUFFIX
    text = " ".join(_DOC.read_text(encoding="utf-8").split())
    assert "$G6_HOME/improvement/record_approvals/" in text and "a folder every project shares" in text


def _strings(path: Path) -> set[str]:
    """Every string constant in a module that is not a docstring: where a file name would have to be written."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)}
    return {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)
            and id(node) not in docs}


def test_every_stored_kind_has_a_finite_retention():
    # inventory, from the code: a file name is written in policy.py and nowhere else in the package, and every name
    # there has a period (or is the one file the person writes)
    for path in sorted(_PACKAGE.rglob("*.py")):
        if path.name != "policy.py":
            assert not {s for s in _strings(path) if _FILE_NAME.search(s)}, path.name
    names = {s for s in _strings(_PACKAGE / "policy.py") if _FILE_NAME.search(s)}
    assert names and names == set(policy.FILES)
    for name, kind in policy.FILES.items():
        if kind in ("person", "sidecar"):           # the person's own file; a sidecar goes with the file it serves
            continue
        days = policy.RETENTION_DAYS[kind]
        assert isinstance(days, int) and 0 < days <= 3650, name
    assert set(policy.FILES.values()) - {"person", "sidecar"} == set(policy.RETENTION_DAYS)
    assert {name for name, kind in policy.FILES.items() if kind == "sidecar"} == set(policy.SIDECARS)
    assert tuple(name for name, kind in policy.FILES.items() if kind == "person") == policy.PERSON_FILES
    assert policy.PERSON_FILES == ("corrections.json",)


def test_policy_doc_states_each_period():
    text = " ".join(_DOC.read_text(encoding="utf-8").split())
    assert policy.POLICY_VERSION in text
    for kind, days in policy.RETENTION_DAYS.items():
        assert re.search(rf"\b{kind}\b[^|]*\|[^|]*\b{days} days\b", text), kind
    for name in policy.FILES:
        assert name.lstrip(".") in text, name
    for field in policy.RECEIPT_FIELDS:
        assert f"`{field}`" in text
    assert "G6_WORKFLOW_RECORD=off" in text and "on by default" in text
    assert "second worktree is a second project" in text


def test_the_record_is_on_by_default_and_off_when_the_person_says_off(monkeypatch):
    # owner ruling, 2026-11-25: the default changed on purpose, from off to on; the off switch is kept
    monkeypatch.delenv(policy.RECORD_ENV, raising=False)
    assert policy.ON_BY_DEFAULT is True
    assert policy.enabled() == (True, "")
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    assert policy.enabled() == (True, "")
    monkeypatch.setenv(policy.RECORD_ENV, "off")
    on, why = policy.enabled()
    assert on is False and f"{policy.RECORD_ENV}=off" in why
    monkeypatch.setenv(policy.RECORD_ENV, "Zebra-77")
    on, why = policy.enabled()
    assert on is False and "cannot read" in why and "Zebra-77" not in why


@pytest.mark.parametrize("value", ["", " ", "ON", "yes", "1", "true", "on ", "off\n", "on;off", "Zebra-77"])
def test_unreadable_switch_value_turns_collection_off(monkeypatch, value):
    monkeypatch.setenv(policy.RECORD_ENV, value)
    on, why = policy.enabled()
    assert on is False and "cannot read" in why and "Zebra-77" not in why      # the value is not repeated


def test_the_default_is_one_constant(monkeypatch):
    monkeypatch.delenv(policy.RECORD_ENV, raising=False)
    monkeypatch.setattr(policy, "ON_BY_DEFAULT", False)
    on, why = policy.enabled()
    assert on is False and f"{policy.RECORD_ENV}=on" in why
    monkeypatch.setenv(policy.RECORD_ENV, "off")
    assert policy.enabled()[0] is False


def test_receipt_fields_are_the_declared_minimum():
    assert policy.RECEIPT_FIELDS == ("policy_version", "scope", "scope_id_sha256", "removed", "at", "reason")


def test_fu4_surviving_policy_sentences_stay_stated():
    text = " ".join(_DOC.read_text(encoding="utf-8").split())
    sentences = (
        # Follow-up 2 repair 2: R2-1 includes the corrections-lock wait, with the receipt lock still busy.
        "Likewise an export or corrections started while a deletion, an expiry, another export or corrections "
        "holds that lock can reply `incomplete`. While the receipt lock stays busy, the lock waits total "
        "up to the lock's timeout for a direct export, or up to twice the lock's timeout for direct corrections, "
        "which takes the corrections lock first. They total up to twice the lock's timeout for "
        "g6_workflow_export, or up to three times the lock's timeout for g6_workflow_correct, because "
        "their expiry waits first; asking again works.",
        # Follow-up 2 repair 1: D3 pins the non-plain receipt state and its cost and way out.
        "If receipts.jsonl cannot be read because of a file error or because it is not a plain file "
        "(for example, it has a second name), deletion is incomplete before removal and expiry skips "
        "receipt retention; the earlier receipts are kept.",
        "Cost: until receipts.jsonl is put right by hand (for example, its other name removed), deletion "
        "and expiry remove nothing from it, receipt lines past their period stay, and a deletion replies "
        "`incomplete`; once it is put right, asking again finishes the deletion.",
        # Review 2 mutant D5: retained unreadable receipts are an exception to the retention claim.
        "Cost: receipts can miss an expiry; this alone keeps nothing longer, except for receipt lines kept "
        "when receipts.jsonl cannot be read, as stated above.",
        # D3: only project is named as the other scope.
        "An export written no later than that unfinished line, an export that cannot be read "
        "or parsed, or an export for any other scope (project) is dropped.",
        # D4: task, run and expiry can leave empty session locks.
        "A task or run deletion, or an expiry, can also leave a session's empty lock files.",
        # D5: junctions, pipes and every symbolic link are covered.
        "When that lock path exists and `lstat` says it is not a regular file (anything but a regular file: "
        "a folder or junction, a device or pipe, or any symbolic link, even one to a regular file), export and "
        "corrections go on without the receipt lock, and a delete row in corrections removes nothing.",
        # D6: a retry's count includes the export files it removes.
        "The retry completes the line with its earlier count plus any export files removed.",
    )
    for sentence in sentences:
        assert " ".join(sentence.split()) in text, sentence
