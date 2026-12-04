"""Lead rerun of review 1's C2 with a target under the 128,000-byte manifest limit (self-contained copy of
test_prefix.py's exercise, which is not committed: its own candidate exceeds that limit)."""
import json
import time
from pathlib import Path

from g6.harness import completion_loop as loop, investigator as inv


def exercise(tmp_path, target):
    rule = "add returns the sum"
    record = dict(id="rule", kind="symptom", path="tests/test_rule.py", quotes=[rule],
                  target=target, rationale="Check the stated rule.")
    class Caller:
        timeout = 600
        def complete(self, system, user):
            return json.dumps({"probes": [record | {"source": "def test_rule():\n    assert True\n"}]})
    request = inv.RoundRequest(workspace=tmp_path, base=tmp_path / "base", patch=tmp_path / "patch",
        issue=rule, diff="", instruction="plan", round=1, seconds=10, results=[], refused=[], change_map={},
        grep=[], context_cuts={}, repo=tmp_path, data={})
    before = inv._inventory(tmp_path, time.monotonic() + 30)
    inv.CompletionSession(Caller(), "codex").run(request)
    report = inv.InvestigationReport()
    after = inv._inventory(tmp_path, time.monotonic() + 30)
    admitted, edited = inv._admit(tmp_path, before, after, report, 1, set(), set())
    assert not edited and len(admitted) == 1, report.refused
    report.results = [inv.ProbeResult(probe=admitted[0][0], quotes_verified=True, base="failed", patch="passed",
        receipts=inv.Receipts(base="b", patch="p"), written_by="investigator", round=1).model_dump()]
    report.sources[record["path"]] = admitted[0][1]
    token = loop._STOP_INVESTIGATION.set({"report": report})
    try:
        prefix = loop._reproduction_prefix()
        fits = loop._read_whole("+return a+b\n", rule)
        sent, _ = loop._masked_pack(None, loop.Shown("+return a+b\n", "+return a+b\n", False), rule, "review " + "0"*32)
    finally:
        loop._STOP_INVESTIGATION.reset(token)
    return prefix, fits, sent


def test_lead_admitted_metadata_under_manifest_limit_is_bounded(tmp_path):
    prefix, fits, sent = exercise(tmp_path, "ordinary target " * 7000)
    assert len(prefix) <= 16_300 and fits and "candidate.patch:" in sent, (
        len(prefix), fits, "candidate.patch:" in sent)


def test_lead_control_small_admitted_probe_preserves_task_and_patch(tmp_path):
    prefix, fits, sent = exercise(tmp_path, "calc:add")
    assert len(prefix) < 16_300 and fits and "candidate.patch:" in sent