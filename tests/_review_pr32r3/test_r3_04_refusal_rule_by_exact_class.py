# Review 3 of PR #32, finding R3-04: ``_record_refusal`` picks G6's words by the EXACT exception class.
# investigator.py 505-508: ``{OSError: ..., SyntaxError: ..., ...}.get(type(exc), "record is invalid")``. The errors a
# probe file really raises are subclasses: a bad indent raises IndentationError (a SyntaxError), a file that is not
# UTF-8 raises UnicodeDecodeError (a ValueError), a read that fails raises PermissionError or FileNotFoundError (OSErrors).
# Each falls to "record is invalid", which names the record (valid here) instead of the file, so the round's feedback
# tells the model the wrong rule (R2-03's ruling: "fixed G6 words per rule").
from __future__ import annotations

import json

import pytest


def one_file_round(kit, data: bytes):
    def write(request):
        record = kit.probe("symptom")
        path = request.workspace / record["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        (request.workspace / "probes.json").write_text(json.dumps([record]), encoding="utf-8")
    return write


def reason(kit, data):
    report, _ = kit.investigate([one_file_round(kit, data)], max_rounds=1)
    assert len(report.refused) == 1 and not report.results, report.refused
    return report.refused[0]["reason"]


def test_finding_a_probe_with_a_bad_indent_is_told_it_must_be_valid_python(kit):
    # observed: "record refused (IndentationError): record is invalid"
    assert reason(kit, b"def test_probe():\nassert True\n").endswith("probe must be valid Python")


def test_finding_a_probe_file_that_is_not_utf8_is_not_called_an_invalid_record(kit):
    # observed: "record refused (UnicodeDecodeError): record is invalid"
    assert not reason(kit, b"def test_probe():\n    assert '\xff'\n").endswith("record is invalid")


@pytest.mark.parametrize("cls", [PermissionError, FileNotFoundError])
def test_finding_a_read_failure_of_a_subclass_is_told_the_file_could_not_be_read(kit, cls):
    exc = cls(13, "synthetic")
    # observed: "record refused (PermissionError): record is invalid" (and FileNotFoundError alike)
    assert kit.mod._record_refusal(exc).endswith("probe file could not be read")


def test_control_a_plain_syntax_error_is_told_it_must_be_valid_python(kit):
    assert reason(kit, b"def test_probe(:\n    assert True\n") == \
        "record refused (SyntaxError): probe must be valid Python"


def test_control_a_plain_oserror_is_told_the_file_could_not_be_read(kit):
    assert kit.mod._record_refusal(OSError("x")) == "record refused (OSError): probe file could not be read"
