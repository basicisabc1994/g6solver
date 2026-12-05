# SPDX-License-Identifier: Apache-2.0
"""``g6_record`` (0.3.0 deferral 1, plan revision 8d): a read-only MCP read-back of a project's workflow record, the
same events the card at "done" cites, each by event id and SHA-256, and a RECORD.md refresh on request.

What turns on at issuance: the tool is registered only once ``g6_record`` is declared in
``g6.core.consent_declarations`` (TOOLS and TOOL_ARGUMENTS, certificate-bound). Until that hunk lands the tool is
absent from the server; these tests add the same declaration for their own duration (``issued``), as
``tests/distill/wire_declarations.py`` does, and are unchanged by it once it is issued."""
from __future__ import annotations

import asyncio
import json
import re
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest

pytest.importorskip("fastmcp")

from g6.core import consent_declarations as declared  # noqa: E402
from g6.harness import patch_report  # noqa: E402
from g6.harness.workflow import adapters, evidence, policy  # noqa: E402
from g6.harness.workflow import record as rec  # noqa: E402
from g6.mcp import build_server  # noqa: E402
from g6.mcp import workflow as tools  # noqa: E402
from tests.harness.test_evidence_copy import _obeys  # noqa: E402
from tests.workflow.kit import Step, call, loop_state, make_repo  # noqa: E402

TASK_TEXT = "make the widget count stable"
ARGUMENTS = {"repo": "pointer", "days": "content", "write": "content"}


@contextmanager
def issued():
    """The declaration the issuance commit adds; a no-op once it is in consent_declarations."""
    with patch.dict(declared.TOOLS, {"g6_record": declared.contract("client_request", "client_workflow")}), \
            patch.dict(declared.TOOL_ARGUMENTS, {"g6_record": dict(ARGUMENTS)}):
        yield


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6-home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    return make_repo(tmp_path / "repo")


@pytest.fixture
def granted(repo, accepted_cloud_dialog):
    accepted_cloud_dialog(rec.workflow_source(rec.project_id(repo)), "openai:codex", text="workflow record")
    return repo


def _session(repo, tmp_path, *, at: str | None = None) -> None:
    """One real completion-loop session, observed through the adapters as the Stop hook observes it."""
    folder = tmp_path / "session-a"
    folder.mkdir(exist_ok=True)
    done = loop_state(2, done=True, ending="open")
    assert adapters.observe_loop(repo, TASK_TEXT, folder, done, Step("stop", "open"), at=at or rec.now()) == ""


def _record(folder, **arguments) -> dict:
    with issued():
        return call(build_server(), "g6_record", {"repo": str(folder), **arguments})


def test_registered_exactly_when_declared_and_with_the_declared_arguments():
    names = set(asyncio.run(build_server().get_tools()))
    assert ("g6_record" in names) == ("g6_record" in declared.TOOLS)        # what the issuance hunk turns on
    with issued():
        registered = asyncio.run(build_server().get_tools())
    tool = registered["g6_record"]
    assert tool.fn._g6_declaration == declared.contract("client_request", "client_workflow")
    assert set(tool.parameters["properties"]) == set(ARGUMENTS)
    assert "g6_record" in tools.TOOLS and "g6_record" not in tools.LIFECYCLE


def test_reads_back_a_recorded_session_with_the_cards_citations(granted, tmp_path):
    _session(granted, tmp_path)
    reply = _record(granted, days=7)
    assert reply["ok"] is True and reply["completion_state"] == "qualified-draft"
    result = reply["result"]
    project, task = adapters.identities(granted, TASK_TEXT)
    stored = rec.ProjectRecord(project).events(task=task)
    assert result["status"] == "read" and result["recording"] is True and result["days"] == 7
    assert [row["event_id"] for row in result["events"]] == [e.event_id for e in reversed(stored)]   # newest first
    by_id = {row["event_id"]: row for row in result["events"]}
    for one in stored:
        assert by_id[one.event_id]["sha256"] == evidence.digest(one.to_body())
        assert by_id[one.event_id]["kind"] == one.kind
    # every event the card at "done" cites is in the read-back, under the same id and digest
    card = patch_report.card({}, {"workflow_evidence": evidence.read(granted, TASK_TEXT)})
    assert card["justification"]
    for cited in card["justification"]:
        assert by_id[cited["event_id"]]["sha256"] == cited["sha256"]
        assert by_id[cited["event_id"]]["kind"] == cited["kind"]
    counts = result["counts"]
    assert counts["reproduced"] >= 1 and counts["events"] == len(stored)
    finding = result["findings"][0]
    assert finding["event_id"] in by_id and finding["state"] == "open at the stop" and finding["labels"] == []
    assert not (rec.ProjectRecord(project).root / policy.RECORD_MD).exists()        # read-only unless asked


def test_the_persons_label_is_shown_on_its_finding(granted, tmp_path):
    from g6.harness.workflow import lifecycle

    _session(granted, tmp_path)
    finding = _record(granted)["result"]["findings"][0]
    folder = rec.ProjectRecord(rec.project_id(granted)).root
    (folder / "corrections.json").write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": [
        {"target": finding["event_id"], "action": "annotate", "note": "a real defect", "by": "A person"}]}),
        encoding="utf-8")
    assert call(build_server(), "g6_workflow_correct", {"repo": str(granted)})["result"]["applied"] == 1
    labelled = _record(granted)["result"]
    shown = next(f for f in labelled["findings"] if f["event_id"] == finding["event_id"])
    assert [(label["by"], label["note"]) for label in shown["labels"]] == [("A person", "a real defect")]
    assert any(row["kind"] == "annotation" for row in labelled["events"])


def test_the_window_counts_only_events_inside_it(granted, tmp_path):
    old = rec.format_time(datetime.now(UTC) - timedelta(days=40))
    _session(granted, tmp_path, at=old)
    assert _record(granted, days=30)["result"]["events"] == []
    assert _record(granted, days=30)["result"]["counts"]["events"] == 0
    assert _record(granted, days=60)["result"]["events"]


def test_write_refreshes_record_md_through_the_export(granted, tmp_path):
    _session(granted, tmp_path)
    result = _record(granted, write=True)["result"]
    path = rec.ProjectRecord(rec.project_id(granted)).root / policy.RECORD_MD
    assert result["record_file"] == str(path) and path.is_file()
    text = path.read_text(encoding="utf-8")
    assert all(f"`{row['event_id']}`" in text for row in result["events"][:12] if row["kind"] != "inspection")


def test_withheld_without_the_persons_grant(repo, tmp_path):
    _session(repo, tmp_path)
    reply = _record(repo)
    stored = rec.ProjectRecord(rec.project_id(repo)).events()
    said = json.dumps(reply)
    assert stored and not any(e.event_id in said for e in stored)


def test_off_still_reads_what_is_retained_and_says_it_is_off(granted, tmp_path, monkeypatch):
    _session(granted, tmp_path)
    monkeypatch.setenv(policy.RECORD_ENV, "off")
    result = _record(granted)["result"]
    assert result["recording"] is False and result["recording_note"]      # the setting's name is left out for agents
    assert result["events"]


def test_an_empty_record_claims_nothing(granted):
    reply = _record(granted)
    result = reply["result"]
    assert result["events"] == [] and result["findings"] == [] and result["counts"]["checked"] == 0
    assert "nothing here establishes that work was checked" in reply["warning_card"]["message"].lower()


@pytest.mark.parametrize("arguments", [{"repo": "relative/path"}, {"days": 0}, {"days": 181}])
def test_refuses_what_it_cannot_read(repo, arguments):
    reply = _record(repo, **arguments)
    assert reply["ok"] is False and "G6_E_INPUT_VALIDATION" in reply["error"]


def test_every_g6_record_template_obeys_the_claims_rule(granted, tmp_path):
    with issued():
        description = asyncio.run(build_server().get_tools())["g6_record"].description
    _obeys(description)
    for text in (*tools.RECORD_WORDS.values(),):
        _obeys(text)
    _session(granted, tmp_path)
    for reply in (_record(granted), _record(granted, days=1, write=True)):
        card = reply["warning_card"]
        for text in (card["message"], card["suggested_action"], *(f["state"] for f in reply["result"]["findings"])):
            _obeys(text)
            assert not re.search(r"\bwould\b|\bprevent", text, re.IGNORECASE)      # no counterfactuals
        # a finding is reproduced until the person labels it; a rate is never shown
        assert "rate" not in reply["result"] and "reproduced findings" in card["message"]
