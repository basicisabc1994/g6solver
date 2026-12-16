# SPDX-License-Identifier: Apache-2.0
"""W5 (3): weakening a field or relying on _small must lose these checks."""
import pytest

from g6.harness.workflow.record import EventRefused, Ref
from tests.workflow.w5_contract_fixture import COMMON, EXPECTED, sample


def schema():
    from g6.harness.workflow import typed_schema
    return typed_schema


def test_registry_equals_the_five_transcribed_tables():
    assert len(EXPECTED) == 64  # LEAD NOTE 2026-12-09 (w2b fu r1, ruling 1): + question_dispatch_cancelled
    from tests.workflow.test_w2a_registry import ADDITIONS
    expected = {kind: {**fields, **ADDITIONS.get(kind, {})} for kind, fields in EXPECTED.items()}
    assert dict(schema().REGISTRY) == expected
    assert dict(schema().COMMON) == COMMON


@pytest.mark.parametrize("kind", EXPECTED)
def test_every_field_rejects_prose_paths_wrong_types_and_unknown_keys(kind):
    module = schema()
    good = sample(kind, optional=True)
    assert module.validate(kind, good) == ()
    for key in good:
        for bad in ("planted prose with spaces", "/absolute/secret", "Z:\\secret", None, {}):
            result = module.validate(kind, {**good, key: bad})
            assert result and result[0] in module.REASONS, (kind, key)
            assert "secret" not in repr(result) and "planted" not in repr(result)
        if not EXPECTED[kind][key].endswith("?"):
            assert module.validate(kind, {k: v for k, v in good.items() if k != key}) == ("required_key",)
    for key in (*good, "innocent", "text", "source", "reason", "path", 3):
        if key not in good:
            assert module.validate(kind, {**good, key: "a" * 64}) == ("unknown_key",)
    assert module.validate(kind, {str(i): i for i in range(51)}) == ("item_limit",)


@pytest.mark.parametrize("kind", EXPECTED)
def test_numeric_and_collection_boundaries(kind):
    module, good = schema(), sample(kind, optional=True)
    for key, spec in EXPECTED[kind].items():
        spec = spec.removesuffix("?")
        if spec in ("U", "N", "P", "1"):
            for bad in (True, False, -1, float("nan"), float("inf"), -float("inf")):
                assert module.validate(kind, {**good, key: bad}) == ("field_type",)
        if spec == "U":
            assert module.validate(kind, {**good, key: 2**53 - 1}) == ()
            for bad in (2**53, 1.0):
                assert module.validate(kind, {**good, key: bad})
        if spec == "P":
            for bad in (0, 1, 1.01):
                assert module.validate(kind, {**good, key: bad})
        if spec == "N":
            assert module.validate(kind, {**good, key: 10**400}) == ("field_type",)
            assert module.validate(kind, {**good, key: 2**53 - 1}) == ()
            assert module.validate(kind, {**good, key: float(2**53)}) == ("field_type",)
        if spec in ("N", "P"):
            assert module.validate(kind, {**good, key: -0.0}) == ("field_type",)
        if spec == "P":
            assert module.validate(kind, {**good, key: -0.5}) == ("field_type",)
        if spec == "H":
            assert module.validate(kind, {**good, key: "A" * 64}) == ("field_type",)
        if spec == "H[]":
            assert module.validate(kind, {**good, key: ["a" * 64] * 50}) == ()
            assert module.validate(kind, {**good, key: ["a" * 64] * 51}) == ("item_limit",)


def test_unknown_kind_is_closed_and_optional_absence_is_named():
    assert schema().validate("not_registered", {}) == ("unknown_kind",)
    good = sample("hook_observed")
    assert schema().missing_fields("hook_observed", good) == ("invocation_id", "elapsed_ms", "stop_hook_active")


@pytest.mark.parametrize("kind", ["process_artifact", "inventory", "manifest", "calibration", "memory_entry", "candidate"])
def test_new_refs_are_opaque_digests_only(kind):
    assert Ref(kind, "a" * 64, "b" * 64).kind == kind
    for ident in ("plain-code", "/absolute/file", "x" * 63):
        with pytest.raises(EventRefused):
            Ref(kind, ident, "b" * 64)
    with pytest.raises(EventRefused):
        Ref("unknown_kind", "a" * 64, "b" * 64)
# S06: the version is a literal, not a positive counter.
@pytest.mark.parametrize("version", [2, 17])
def test_version_is_exactly_one(version):
    assert schema().validate("hook_observed", {**sample("hook_observed"), "w_version": version}) == ("field_type",)
