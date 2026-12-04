# SPDX-License-Identifier: Apache-2.0
import pytest


@pytest.mark.parametrize("source_class,recorded_class", [
    ("base_test", "base_test"), ("import_contract", "base_documentation"),
])
def test_wave5_derived_quote_records_bound_bytes_only(monkeypatch, source_class, recorded_class):
    from types import SimpleNamespace
    from g6.harness import model_free_probes as probes, session_frame, source_quotes
    seen = []
    raw = b"prefix quote suffix"
    quote = probes._blob_quote(raw, "words.py", None, source_class)
    tree = SimpleNamespace(change=SimpleNamespace(base_commit="base"),
                           _model_free_blobs={("base", "words.py"): raw})
    derived = probes.Derived(quotes={"probe": [quote]})
    monkeypatch.setattr(source_quotes, "record", lambda *a, **kw: seen.append((a, kw)))
    with session_frame.use(SimpleNamespace(boundary="boundary")):
        probes._record_quotes(tree, derived, "a" * 64)
    assert seen == [(("boundary", raw, raw, 0, recorded_class), {"artifact_sha256": "a" * 64})]
    with session_frame.use(None):
        probes._record_quotes(tree, derived, "a" * 64)
    assert len(seen) == 1


@pytest.mark.parametrize("quote,offset,matched", [
    (b"Return the input unchanged.\r\n", 7, True),
    (b"Returns its input.", 7, False),
    (b"Return the input unchanged.\n", 7, False),
    (b"Return  the input unchanged.\r\n", 7, False),
    (b"Return the input unchanged.\r\n", 8, False),
    (b"", -1, False), (b"", 100, False), (b"x", True, False),
])
def test_baseline_quote_is_byte_exact(quote, offset, matched):
    from g6.harness.source_quotes import check
    assert check(b'def f:"Return the input unchanged.\r\n"', quote, offset) is matched


def test_record_contains_only_digests_and_patch_binding(monkeypatch):
    from g6.core.cloud_consent import sha256
    from g6.harness import source_quotes
    from g6.harness.workflow import typed_writer, typed_schema
    from g6.harness.workflow_boundary import EventBoundary
    calls = []
    monkeypatch.setattr(typed_writer, "append_typed", lambda *a, **kw: calls.append((a, kw)))
    source_quotes.record(EventBoundary(None, "a" * 64, "b" * 32, "c" * 64, "repair"),
                         b"secret quote", b"quote", 7, "base_docstring", artifact_sha256="d" * 64)
    args, kw = calls[0]
    assert args[-1] == "source_checked" and kw["artifact_sha256"] == "d" * 64
    assert kw["data"] == dict(source_sha256=sha256(b"secret quote"), quote_sha256=sha256(b"quote"),
                              offset=7, length=5, match=True, source_class="base_docstring")
    assert not typed_schema.validate("source_checked", dict(kw["data"], w_version=1, session_id="c"*64,
                                                           seq=0, phase="repair"))


def test_workflow_off_keeps_quote_result(monkeypatch):
    from g6.harness.source_quotes import check, record
    from g6.harness.workflow_boundary import EventBoundary
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    assert check(b"a", b"a", 0)
    assert record(EventBoundary(None, "a"*64, "b"*32, "c"*64, "unknown"), b"a", b"a", 0,
                  "caller", artifact_sha256="d"*64).status == "off"


# Repair 1 (review 1 of 580695eb)
def _repair_boundary():
    from g6.harness.workflow_boundary import EventBoundary
    return EventBoundary(None, "a" * 64, "b" * 32, "c" * 64, "repair")


@pytest.mark.parametrize("digest", ["", None, "A" * 64, "a" * 63, 5])
@pytest.mark.parametrize("setting", ["on", "off"])
@pytest.mark.parametrize("writer", ["custody", "quote", "admission"])
def test_t20_all_writers_require_patch_before_writer(monkeypatch, digest, setting, writer):
    from g6.harness import probe_custody as pc, source_quotes as sq, signal_admission as sa
    from g6.harness.workflow import typed_writer
    from dataclasses import replace
    monkeypatch.setenv("G6_WORKFLOW_RECORD", setting)
    monkeypatch.setattr(typed_writer, "append_typed", lambda *a, **kw: pytest.fail("invalid patch reached writer"))
    saved = pc.save("unused", b"x", dict(review_sha256="a" * 64))
    assert saved.status == "error" and saved.artifact_sha256 == ""
    boundary = _repair_boundary()
    if writer == "custody":
        result = pc.record(boundary, replace(saved, artifact_sha256=digest))
    elif writer == "quote":
        result = sq.record(boundary, b"source", b"quote", 0, "caller", artifact_sha256=digest)
    else:
        result = sa.record(boundary, sa.Admission(False, "missing"), artifact_sha256=digest)
    assert (result.status, result.missing) == ("missing", ("envelope_invalid",))


def test_t20_real_store_rejects_unbound_observations(tmp_path, monkeypatch):
    from g6.harness import probe_custody as pc, source_quotes as sq, signal_admission as sa
    from g6.harness.workflow.record import ProjectRecord
    from g6.harness.workflow_boundary import EventBoundary
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "on")
    record = ProjectRecord("a" * 64)
    run = record.start_run("b" * 64, "loop_session", "origin", baseline_sha256="c" * 64)
    boundary = EventBoundary(record, "b" * 64, run, "d" * 64, "repair")
    before = list(record.events())
    saved = pc.save("unused", b"x", dict(review_sha256="a" * 64))
    results = [pc.record(boundary, saved),
               sq.record(boundary, b"source", b"quote", 0, "caller", artifact_sha256=""),
               sa.record(boundary, sa.Admission(False, "missing"), artifact_sha256="")]
    assert all(r.status == "missing" for r in results)
    assert list(record.events()) == before


@pytest.mark.parametrize("bad", ["text", bytearray(b"text"), memoryview(b"text")])
@pytest.mark.parametrize("position", ["source", "quote"])
def test_t21_record_requires_exact_bytes(monkeypatch, bad, position):
    from g6.harness import source_quotes as sq
    from g6.harness.workflow import typed_writer
    monkeypatch.setattr(typed_writer, "append_typed", lambda *a, **kw: pytest.fail("nonbytes reached writer"))
    source, quote = (bad, b"text") if position == "source" else (b"text", bad)
    result = sq.record(_repair_boundary(), source, quote, 0, "caller", artifact_sha256="d" * 64)
    assert (result.status, result.missing) == ("missing", ("field_type",))


@pytest.mark.parametrize("source,quote", [(None, b"quote"), (b"source", None), (None, None)])
def test_t22_no_hashing_before_byte_checks(monkeypatch, source, quote):
    from g6.harness import source_quotes as sq
    monkeypatch.setattr(sq, "sha256", lambda *a: pytest.fail("nonbytes were hashed"))
    result = sq.record(_repair_boundary(), source, quote, 0, "caller", artifact_sha256="d" * 64)
    assert (result.status, result.missing) == ("missing", ("field_type",))


def test_q02_boolean_offset_is_not_one():
    from g6.harness.source_quotes import check
    assert check(b"ab", b"b", True) is False


def test_q05_record_recomputes_mismatch(monkeypatch):
    from g6.harness import source_quotes as sq
    from g6.harness.workflow import typed_writer
    calls = []
    monkeypatch.setattr(typed_writer, "append_typed", lambda *a, **kw: calls.append(kw))
    sq.record(_repair_boundary(), b"source", b"absent", 0, "caller", artifact_sha256="d" * 64)
    assert calls[0]["data"]["match"] is False


def test_q07_optional_requirement_is_carried(monkeypatch):
    from g6.harness import source_quotes as sq
    from g6.harness.workflow import typed_writer
    calls = []
    monkeypatch.setattr(typed_writer, "append_typed", lambda *a, **kw: calls.append(kw))
    sq.record(_repair_boundary(), b"source", b"source", 0, "caller", artifact_sha256="d" * 64,
              requirement_sha256="e" * 64)
    assert calls[0]["data"]["requirement_sha256"] == "e" * 64


def test_q08_later_substring_is_not_at_offset():
    from g6.harness.source_quotes import check
    assert check(b"prefix quote", b"quote", 0) is False


def test_q09_mutable_quote_is_not_exact_bytes():
    from g6.harness.source_quotes import check
    assert check(b"quote", bytearray(b"quote"), 0) is False
