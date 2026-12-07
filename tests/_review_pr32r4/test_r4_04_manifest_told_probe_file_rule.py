# Review 4 of PR #32, finding R4-04: the R3-04 repair's word list (investigator.py 510-514) is used for the manifest as
# well as for probe records (``_admit`` 555-556), so a probes.json that is not UTF-8 is told "probe file must be
# UTF-8", and a probes.json that cannot be read for an OSError subclass is told "probe file could not be read". The
# model is told to fix a probe file when the manifest is at fault. At 6c2cef28 the first said "record is invalid".
# Every word is still G6's (R-F08 holds).
from __future__ import annotations

from pathlib import Path

import pytest


def manifest_bytes(data):
    def write(request):
        (request.workspace / "probes.json").write_bytes(data)
    return write


def test_finding_a_manifest_that_is_not_utf8_is_not_told_the_probe_file_rule(kit):
    report, _ = kit.investigate([manifest_bytes(b'[{"id": "\xff"}]')], max_rounds=1)
    reasons = [row["reason"] for row in report.refused]
    # observed: ['record refused (UnicodeDecodeError): probe file must be UTF-8']
    assert len(reasons) == 1 and "probe file" not in reasons[0], reasons


def test_finding_a_manifest_read_failure_is_not_told_the_probe_file_rule(kit, monkeypatch):
    real = Path.read_text

    def read_text(self, *args, **kwargs):
        if self.name == "probes.json":
            raise PermissionError(13, "denied")
        return real(self, *args, **kwargs)

    def write(request):
        (request.workspace / "probes.json").write_text("[]", encoding="utf-8")
        monkeypatch.setattr(Path, "read_text", read_text)

    report, _ = kit.investigate([write], max_rounds=1)
    reasons = [row["reason"] for row in report.refused]
    # observed: ['record refused (PermissionError): probe file could not be read']
    assert len(reasons) == 1 and "probe file" not in reasons[0], reasons


def test_control_a_probe_file_that_is_not_utf8_is_told_the_probe_file_rule(kit):
    record = kit.probe("alpha")

    def write(request):
        (request.workspace / record["path"]).write_bytes(b"def test_probe():\n    assert '\xff'\n")
        (request.workspace / "probes.json").write_text(__import__("json").dumps([record]), encoding="utf-8")

    report, _ = kit.investigate([write], max_rounds=1)
    assert [row["reason"] for row in report.refused] == [
        "record refused (UnicodeDecodeError): probe file must be UTF-8"]


@pytest.mark.parametrize("data,words", [(b"[{", "manifest must be valid JSON"),
                                        (b"{}", "probes.json must be a bounded array of Probe records")])
def test_control_other_manifest_faults_are_told_the_manifest_rule(kit, data, words):
    report, _ = kit.investigate([manifest_bytes(data)], max_rounds=1)
    assert len(report.refused) == 1 and words in report.refused[0]["reason"]
