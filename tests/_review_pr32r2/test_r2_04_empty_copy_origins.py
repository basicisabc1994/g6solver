# Review 2 of PR #32, finding R2-04: ``ToolSession.run(..., copy_origins=())`` declares no folder at all.
# completion_loop.py 428: ``directories=(cwd, where) if copy_origins is None else copy_origins``. An empty tuple is
# "given", so neither the folder the host starts in nor any origin of its bytes is declared to the sharing check, and
# the round is admitted on the prompt and the agent environment alone.
# No host program is started: ``host_models._run`` is replaced by a recorder and the program is an empty file.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud
from g6.core import host_models

PROVIDER = "anthropic:claude_code"


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6-home"))
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    program = tmp_path / "stand-in-host.exe"      # an empty file; never started
    program.write_text("", encoding="utf-8")
    monkeypatch.setenv("G6_CLAUDE", str(program))
    sent = []

    def run(argv, stdin, cwd, files, env, timeout, name):
        sent.append(SimpleNamespace(argv=list(argv), stdin=stdin, cwd=cwd))
        return 0, json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "done"}), ""

    monkeypatch.setattr(host_models, "_run", run)
    return sent


def send(cwd, **origins):
    from g6.harness.completion_loop import ToolSession

    try:
        ToolSession("").run("synthetic review prompt", cwd, cwd, 30, **origins)
    except Exception as exc:     # a refusal is the expected outcome of the controls
        return type(exc).__name__
    return "sent"


@pytest.fixture
def folders(tmp_path):
    work = tmp_path / "scratch-workspace"
    repo = tmp_path / "person-repository"
    for one in (work, repo):
        one.mkdir()
        (one / "secret_config.py").write_text("TOKEN = 'synthetic'\n", encoding="utf-8")
    return work, repo


def test_finding_an_empty_tuple_of_origins_does_not_send_an_undeclared_folder(host, folders, accepted_cloud_dialog):
    work, repo = folders
    for source in ("model_inputs", "agent_environment"):
        accepted_cloud_dialog(source, PROVIDER, text="synthetic")
    outcome = send(work, copy_origins=())
    # observed: "sent": the host starts in a folder no grant covers and that the request never named
    assert not host, (outcome, "the round reached the host with no folder declared")


def test_control_with_the_default_the_ungranted_folder_stops_the_round(host, folders, accepted_cloud_dialog):
    work, _ = folders
    for source in ("model_inputs", "agent_environment"):
        accepted_cloud_dialog(source, PROVIDER, text="synthetic")
    assert send(work) != "sent" and not host


def test_control_a_granted_origin_is_sent_and_an_ungranted_one_is_not(host, folders, accepted_cloud_dialog):
    work, repo = folders
    for source in ("model_inputs", "agent_environment"):
        accepted_cloud_dialog(source, PROVIDER, text="synthetic")
    assert send(work, copy_origins=(repo,)) != "sent" and not host
    accepted_cloud_dialog(cloud.repository_source(repo), PROVIDER, text="synthetic")
    assert send(work, copy_origins=(repo,)) == "sent" and len(host) == 1
