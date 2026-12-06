# SPDX-License-Identifier: Apache-2.0
"""Evidence custody reaches G6's host store at run time, through the component registry, never by an import (owner
ruling 2026-11-27): when the store cannot be reached, nothing resolves, so every record reads as caller-declared."""
from __future__ import annotations

import pytest

from g6.evidence import custody
from g6.workforce import custody_runs, receipt_store

SUBJECT = "a" * 64


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))


def _stored() -> custody.RunReference:
    receipt = custody_runs.record_run(artifact=SUBJECT, environment_sha256="e" * 64, producer="test",
                                      checks={"t.py::t": {"sha256": "c" * 64, "result": "pass"}})
    return custody.RunReference(receipt, SUBJECT)


def test_evidence_and_the_store_name_the_same_custody_schemas():
    assert (custody.RUN_SCHEMA, custody.CHECKER_SCHEMA) == (receipt_store.RUN_SCHEMA, receipt_store.CHECKER_SCHEMA)


def test_a_run_g6_stored_resolves_through_the_registry():
    held = custody.resolve(_stored())
    assert held is not None and held[0]["schema"] == custody.RUN_SCHEMA and held[0]["producer"] == "test"


class _Registry:
    def __init__(self, module):
        self.module = module

    def get_module(self, name):
        if isinstance(self.module, Exception):
            raise self.module
        return self.module


@pytest.mark.parametrize("module", [KeyError("workforce"), object(), type("M", (), {"custody_store": object()})()],
                         ids=["component_missing", "no_custody_store", "store_without_reader"])
def test_an_unreachable_store_resolves_nothing(monkeypatch, module):
    ref = _stored()
    monkeypatch.setattr(custody, "get_registry", lambda: _Registry(module))
    assert custody.resolve(ref) is None
    assert custody.run_position(ref, check_id="t.py::t", check_sha256="c" * 64, environment_sha256="e" * 64,
                                result="pass") is None


def test_a_reference_of_another_type_or_for_other_bytes_resolves_nothing():
    ref = _stored()
    assert custody.resolve((ref.receipt_id, ref.artifact_sha256)) is None
    assert custody.resolve(custody.RunReference(ref.receipt_id, "b" * 64)) is None
    assert custody.resolve(custody.RunReference("0" * 64, SUBJECT)) is None
