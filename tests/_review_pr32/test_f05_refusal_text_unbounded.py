# Review 1 of PR #32, finding F05: a refusal's ``reason`` is ``str(exc)`` with no bound. ``_refuse`` cuts ``id`` to 64
# and ``path`` to 300 characters, but pydantic's message names every extra key and echoes the reply's own values, so
# one manifest inside MAX_MANIFEST_BYTES puts megabytes of model-written text into the report and, with one accepted
# probe beside it, into the next round's prompt.
from __future__ import annotations

import json


def hostile_round(kit, extra_keys: int):
    good = kit.probe()
    junk = {**kit.probe("junk"), **{f"k{i:05d}": 0 for i in range(extra_keys)}}
    manifest = [good, junk]
    assert len(json.dumps(manifest).encode("utf-8")) <= kit.mod.MAX_MANIFEST_BYTES
    return kit.write_round([good], manifest=manifest)


def test_finding_one_refused_record_does_not_put_megabytes_into_the_report_and_the_next_prompt(kit):
    report, session = kit.investigate([hostile_round(kit, 9_500), kit.write_round([])])
    assert len(report.results) == 1 and len(session.requests) == 2
    reason = next(r["reason"] for r in report.refused if r["id"] == "junk")
    assert len(reason) <= 2_000, (len(reason), len(session.requests[1].prompt()))


def test_control_a_record_with_one_extra_key_is_refused_with_a_short_reason(kit):
    report, session = kit.investigate([hostile_round(kit, 1), kit.write_round([])])
    assert len(report.results) == 1
    reason = next(r["reason"] for r in report.refused if r["id"] == "junk")
    # LEAD NOTE 2026-12-01 (R-F08 over R-F05): a refusal reason never echoes record text; the extra key's name must not appear.
    assert "k00000" not in reason and "ValidationError" in reason and len(reason) <= 2_000
