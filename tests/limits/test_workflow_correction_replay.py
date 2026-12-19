# SPDX-License-Identifier: Apache-2.0
"""Correction-file identity outlives its effects; uncertain writes cannot be replayed."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow import record as rec
from g6.harness.workflow.decisions import Decisions
from g6.harness.workflow.feedback import FeedbackStore
from tests.workflow.kit import PROJECT, TASK, event, started


@pytest.fixture
def correction(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv(policy.RECORD_ENV, "on")
    record = rec.ProjectRecord(PROJECT)
    run = started(record)
    record.append(event(run, "suggestion_displayed", data={"intervention": "a" * 64}))
    return record.root / policy.CORRECTIONS


def write(path, rows):
    path.write_text(json.dumps({"schema": lifecycle.CORRECTIONS_SCHEMA, "corrections": rows}), encoding="utf-8")


def elsewhere():
    process = subprocess.run([sys.executable, "-X", "utf8", "-c",
                              "import json; from g6.harness.workflow.lifecycle import apply_corrections; "
                              f"print(json.dumps(apply_corrections({PROJECT!r})))"],
                             capture_output=True, text=True, env=dict(os.environ), timeout=30)
    assert process.returncode == 0, process.stderr
    return json.loads(process.stdout)


@pytest.mark.parametrize("kind", ["feedback", "decision"])
@pytest.mark.parametrize("expire", [False, True])
def test_multiple_choices_replay_once_across_processes_and_expiry(correction, kind, expire):
    rows = ([{"action": kind, "choice": choice, "by": "Fixture"} for choice in ("in", "out")]
            if kind == "feedback" else
            [{"action": kind, "intervention": "a" * 64, "task": TASK, "decision": choice, "by": "Fixture"}
             for choice in ("dismissed", "reopened")])
    write(correction, rows)
    first_at = datetime.now(UTC) - timedelta(days=400 if expire else 1)
    assert lifecycle.apply_corrections(PROJECT, now=first_at)["applied"] == 2
    chain = (FeedbackStore(PROJECT)._chain if kind == "feedback" else Decisions(PROJECT)._chain(TASK, "task"))
    if expire:
        lifecycle.expire(PROJECT)
        assert not chain.path.exists()
    before = chain.path.read_bytes() if chain.path.exists() else None
    result = elsewhere()
    assert (result["applied"], result["already"]) == (0, 2)
    assert (chain.path.read_bytes() if chain.path.exists() else None) == before


def test_replaying_older_file_after_an_edit_does_not_change_latest_choice(correction):
    old = [{"action": "feedback", "choice": "in", "by": "Fixture"}]
    write(correction, old)
    assert lifecycle.apply_corrections(PROJECT)["applied"] == 1
    write(correction, [{"action": "feedback", "choice": "out", "by": "Fixture"}])
    assert lifecycle.apply_corrections(PROJECT)["applied"] == 1
    write(correction, old)
    assert elsewhere()["already"] == 1
    assert FeedbackStore(PROJECT).opted_in()[0] is False


def test_expired_dismissal_is_not_renewed(correction):
    write(correction, [{"action": "decision", "intervention": "a" * 64, "task": TASK,
                        "decision": "dismissed", "by": "Fixture"}])
    assert lifecycle.apply_corrections(PROJECT, now=datetime.now(UTC) - timedelta(days=400))["applied"] == 1
    lifecycle.expire(PROJECT)
    store = Decisions(PROJECT)
    assert not store._chain(TASK, "task").path.exists()
    result = elsewhere()
    assert (result["applied"], result["already"]) == (0, 1)
    assert store.standing("a" * 64, task=TASK, now=datetime.now(UTC), outcome_sha256="")[0] != "suppressed"
    assert not store._chain(TASK, "task").path.exists()


@pytest.mark.parametrize("after_effect", [False, True])
def test_interrupted_choice_is_not_reapplied(correction, monkeypatch, after_effect):
    write(correction, [{"action": "feedback", "choice": "in", "by": "Fixture"}])
    original = FeedbackStore.opt

    def stop_after_write(self, *args, **kwargs):
        if after_effect:
            original(self, *args, **kwargs)
        raise OSError("fixture stopped after the effect")

    with monkeypatch.context() as held:
        held.setattr(FeedbackStore, "opt", stop_after_write)
        with pytest.raises(OSError):
            lifecycle.apply_corrections(PROJECT)
    path = FeedbackStore(PROJECT)._chain.path
    before = path.read_bytes() if path.exists() else None
    result = elsewhere()
    assert result["status"] == "refused" and result["applied"] == 0
    assert (path.read_bytes() if path.exists() else None) == before


@pytest.mark.parametrize("damage", ["json", "project", "stage"])
def test_damaged_checkpoint_refuses_before_any_choice(correction, damage):
    write(correction, [{"action": "feedback", "choice": "in", "by": "Fixture"}])
    lifecycle.apply_corrections(PROJECT)
    path = correction.with_name(correction.name + policy.HEAD)
    if damage == "json":
        path.write_text("not JSON\n", encoding="utf-8")
    elif damage == "project":
        body = json.loads(path.read_text(encoding="utf-8"))
        body["project"] = "f" * 64
        path.write_text(json.dumps(body), encoding="utf-8")
    else:
        path.with_name(path.name + policy.PART).write_text("unfinished", encoding="utf-8")
    before = FeedbackStore(PROJECT)._chain.path.read_bytes()
    with pytest.raises(rec.RecordUnreadable):
        lifecycle.apply_corrections(PROJECT)
    assert FeedbackStore(PROJECT)._chain.path.read_bytes() == before


def test_checkpoint_does_not_disclose_choices_and_follows_project_deletion(correction):
    write(correction, [{"action": "feedback", "choice": "in", "by": "PRIVATE_PERSON"}])
    lifecycle.apply_corrections(PROJECT)
    path = correction.with_name(correction.name + policy.HEAD)
    assert "PRIVATE_PERSON" not in path.read_text(encoding="utf-8")
    lifecycle.delete(PROJECT, scope="task", ident=TASK, by="Fixture")
    assert path.exists() and correction.exists()
    lifecycle.delete(PROJECT, scope="project", by="Fixture")
    assert not path.exists() and not correction.exists()


def test_record_off_does_not_create_a_checkpoint(correction, monkeypatch):
    write(correction, [{"action": "feedback", "choice": "in", "by": "Fixture"}])
    monkeypatch.setenv(policy.RECORD_ENV, "off")
    assert lifecycle.apply_corrections(PROJECT)["status"] == "refused"
    assert not correction.with_name(correction.name + policy.HEAD).exists()
