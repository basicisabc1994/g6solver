# SPDX-License-Identifier: Apache-2.0
import pytest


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
