"""Review 1 of W1a: the three writers against the real typed record store, and the quote check.

Findings fail on 580695eb; each has a passing control beside it. The builder's own tests replace append_typed or
switch the record off, so nothing there shows an event reaching the store."""
import hashlib
import json

import pytest

PATCH = "d" * 64


def sha(body):
    return hashlib.sha256(body).hexdigest()


def manifest(**changes):
    return dict(review_sha256="a" * 64, artifact_sha256=PATCH, **changes)


def raw_lines(boundary):
    """Every byte the record holds for the run, as text: nothing a person wrote may be in it."""
    root = boundary.record.root
    return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in root.rglob("*") if p.is_file())


# ------------------------------------------------------------------------------------------------------------------
# Controls: each writer reaches the real store with a closed, digest-only event bound to the patch.
# ------------------------------------------------------------------------------------------------------------------
def test_control_custody_saved_and_error_reach_the_store_without_content_or_paths(boundary, session, typed_events):
    from g6.harness import probe_custody
    secret = b"def test_secret_probe(): assert token == 'PERSON-TEXT-9731'\n"
    saved = probe_custody.save(session, secret, manifest(outputs={"base/stderr": b"PERSON-TEXT-9731 output"},
                                                         metadata={"command": "pytest PERSON-TEXT-9731"}))
    refused = probe_custody.save(session.parent, secret, manifest())
    results = [probe_custody.record(boundary, one) for one in (saved, refused)]
    assert [r.status for r in results] == ["written", "written"]
    events = [e for e in typed_events(boundary) if e.kind == "custody_saved"]
    assert [(e.data["status"], e.data["reason"]) for e in events] == [("saved", "none"), ("error", "unsafe_path")]
    assert all(e.artifact_sha256 == PATCH for e in events)
    assert events[0].data["check_sha256"] == sha(secret) and events[0].data["manifest_sha256"] == saved.manifest_sha256
    assert events[0].data["source_bytes"] == len(secret) and events[0].data["artifacts"] == 3
    assert events[1].data["manifest_sha256"] == sha(b"") and events[1].data["artifacts"] == 0
    text = raw_lines(boundary)
    assert "PERSON-TEXT-9731" not in text and str(session) not in text and session.name not in text
    assert "completion_loop" not in text and "probe_custody" not in text


def test_control_a_reason_outside_the_closed_list_is_not_written(boundary, typed_events):
    from g6.harness import probe_custody
    odd = probe_custody.Saved("a" * 64, "b" * 64, 1, 1, "error", "cap", artifact_sha256=PATCH)
    result = probe_custody.record(boundary, odd)
    assert (result.status, result.missing) == ("missing", ("field_type",))
    assert [e for e in typed_events(boundary) if e.kind == "custody_saved"] == []


def test_control_source_checked_reaches_the_store_bound_to_the_patch(boundary, typed_events):
    from g6.harness import source_quotes
    source = b'def f():\n    """Return the PERSON-TEXT-9731 unchanged."""\n'
    quote = b"Return the PERSON-TEXT-9731 unchanged."
    offset = source.index(quote)
    hit = source_quotes.record(boundary, source, quote, offset, "base_docstring", artifact_sha256=PATCH,
                               requirement_sha256="e" * 64)
    miss = source_quotes.record(boundary, source, quote, offset + 1, "task", artifact_sha256=PATCH)
    assert (hit.status, miss.status) == ("written", "written")
    events = [e for e in typed_events(boundary) if e.kind == "source_checked"]
    assert [e.data["match"] for e in events] == [True, False]
    assert events[0].data["requirement_sha256"] == "e" * 64 and "requirement_sha256" not in events[1].data
    assert all(e.artifact_sha256 == PATCH and e.data["length"] == len(quote) for e in events)
    assert events[0].data["source_sha256"] == sha(source) and events[0].data["quote_sha256"] == sha(quote)
    assert "PERSON-TEXT-9731" not in raw_lines(boundary)


@pytest.mark.parametrize("offset,source_class", [(-1, "task"), (True, "task"), (2**53, "task"), (0, "issue"),
                                                 (0.0, "task"), (None, "task")])
def test_control_values_outside_the_registry_are_missing_not_written(boundary, typed_events, offset, source_class):
    from g6.harness import source_quotes
    result = source_quotes.record(boundary, b"abc", b"a", offset, source_class, artifact_sha256=PATCH)
    assert (result.status, result.missing) == ("missing", ("field_type",))
    assert [e for e in typed_events(boundary) if e.kind == "source_checked"] == []


# ------------------------------------------------------------------------------------------------------------------
# F6. An observation written with no patch binding: artifact_sha256="" is accepted and the event is stored unbound.
# ------------------------------------------------------------------------------------------------------------------
def test_f6a_a_quote_observation_with_no_patch_digest_is_not_written(boundary, typed_events):
    from g6.harness import source_quotes
    result = source_quotes.record(boundary, b"abc", b"b", 1, "task", artifact_sha256="")
    stored = [e.artifact_sha256 for e in typed_events(boundary) if e.kind == "source_checked"]
    assert (result.status, stored) == ("missing", []), (result.status, stored)


def test_f6b_a_calibration_record_with_no_patch_digest_is_not_written(boundary, typed_events):
    from g6.harness import signal_admission
    result = signal_admission.record(boundary, signal_admission.Admission(False, "missing"), artifact_sha256="")
    stored = [e.artifact_sha256 for e in typed_events(boundary) if e.kind == "signal_calibration"]
    assert (result.status, stored) == ("missing", []), (result.status, stored)


@pytest.mark.parametrize("digest", [None, "D" * 64, "d" * 63, 5])
def test_f6_control_a_malformed_patch_digest_is_missing(boundary, typed_events, digest):
    from g6.harness import signal_admission, source_quotes
    one = source_quotes.record(boundary, b"abc", b"b", 1, "task", artifact_sha256=digest)
    two = signal_admission.record(boundary, signal_admission.Admission(False, "missing"), artifact_sha256=digest)
    assert (one.status, two.status) == ("missing", "missing")
    assert typed_events(boundary) == []


# ------------------------------------------------------------------------------------------------------------------
# F7. source_quotes.record with a source or quote that is not bytes: text is hashed as its UTF-8 form and stored as a
# well-formed mismatch (a comparison that never ran), and None lets a TypeError out of a writer that "never raises".
# ------------------------------------------------------------------------------------------------------------------
def test_f7a_text_instead_of_bytes_is_not_stored_as_a_valid_mismatch(boundary, typed_events):
    from g6.harness import source_quotes
    source, quote = "café returns the input", "café"
    result = source_quotes.record(boundary, source, quote, 0, "task", artifact_sha256=PATCH)
    stored = [(e.data["match"], e.data["length"]) for e in typed_events(boundary) if e.kind == "source_checked"]
    # observed: one event, match False, length 4 (characters), though the quote's five bytes ARE at offset 0
    assert (result.status, stored) == ("missing", []), (result.status, stored)


def test_f7b_a_source_that_is_not_bytes_gives_the_writers_missing_result(boundary, typed_events):
    from g6.harness import source_quotes
    result = source_quotes.record(boundary, None, b"quote", 0, "task", artifact_sha256=PATCH)
    assert result.status == "missing"


def test_f7_control_check_itself_never_matches_text(boundary):
    from g6.harness import source_quotes
    assert source_quotes.check("abc", "a", 0) is False
    assert source_quotes.check(b"abc", "a", 0) is False
    assert source_quotes.check(bytearray(b"abc"), b"a", 0) is False
    assert source_quotes.check(memoryview(b"abc"), b"a", 0) is False


# ------------------------------------------------------------------------------------------------------------------
# The quote check itself: sound.
# ------------------------------------------------------------------------------------------------------------------
SOURCE = 'def f():\r\n    """Return the naïve input\tunchanged."""\r\n'.encode("utf-8")


@pytest.mark.parametrize("quote,offset,expected", [
    (SOURCE, 0, True), (SOURCE[5:], 5, True), (SOURCE[5:], 4, False), (SOURCE[5:], 6, False),
    (b"", 0, True), (b"", len(SOURCE), True), (b"", len(SOURCE) + 1, False), (b"x", len(SOURCE), False),
    (SOURCE[-3:], len(SOURCE) - 3, True), (SOURCE[-3:] + b"x", len(SOURCE) - 3, False),
    (SOURCE[-3:], len(SOURCE) - 2, False), (b"d", -len(SOURCE), False), (b"\n", -1, False),
    (b"d", 2**70, False), (b"d", -2**70, False), (b"d", 0.0, False), (b"d", False, False), (b"d", None, False),
    (b"d", "0", False),
])
def test_quote_matches_only_at_its_offset_inside_the_file(quote, offset, expected):
    from g6.harness.source_quotes import check
    assert check(SOURCE, quote, offset) is expected


def test_no_newline_whitespace_case_or_unicode_form_is_treated_as_equal():
    from g6.harness.source_quotes import check
    at = SOURCE.index(b"Return")
    exact = SOURCE[at:at + 40]
    assert check(SOURCE, exact, at)
    for other in (exact.replace(b"\t", b" "), exact.replace(b"\r\n", b"\n"), exact.lower(), exact.replace(b" ", b"  "),
                  exact.replace("ï".encode(), "ï".encode()), exact.replace("ï".encode(), b"\xef"),
                  exact.rstrip(b'"') + b"'" * 3, b"\xef\xbb\xbf" + exact):
        assert other != exact and not check(SOURCE, other, at), other
    line = SOURCE.index(b"\r\n")
    assert check(SOURCE, b"\r\n", line) and not check(SOURCE, b"\n", line) and check(SOURCE, b"\n", line + 1)


def test_record_computes_the_match_itself_and_takes_no_verdict_from_the_caller(boundary, typed_events):
    import inspect
    from g6.harness import source_quotes
    assert "match" not in inspect.signature(source_quotes.record).parameters
    source_quotes.record(boundary, b"abcdef", b"cd", 3, "caller", artifact_sha256=PATCH)
    assert [e.data["match"] for e in typed_events(boundary) if e.kind == "source_checked"] == [False]


def test_record_off_returns_results_and_writes_nothing(boundary, session, monkeypatch, tmp_path):
    from g6.harness import probe_custody, signal_admission, source_quotes
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    before = raw_lines(boundary)
    saved = probe_custody.save(session, b"kept", manifest())
    assert saved.status == "saved" and probe_custody.load(session, saved.check_sha256) == b"kept"
    assert source_quotes.check(b"kept", b"ept", 1)
    admission = signal_admission.load(tmp_path / "absent.json")
    assert (admission.admitted, admission.reason) == (False, "missing")
    statuses = [probe_custody.record(boundary, saved).status,
                source_quotes.record(boundary, b"kept", b"ept", 1, "task", artifact_sha256=PATCH).status,
                signal_admission.record(boundary, admission, artifact_sha256=PATCH).status]
    assert statuses == ["off", "off", "off"] and raw_lines(boundary) == before
    assert json.loads(json.dumps(saved.manifest_sha256)) == saved.manifest_sha256
