# Review 3 of PR #32, finding R3-06: the R2-04 guard refuses only the one spelling ``()`` of "no folder".
# completion_loop.py 426: ``if copy_origins == ():``. An empty list (or any other empty sequence) is not equal to ``()``,
# so line 430 passes it on as given and the round is declared with no folder, as R2-04 found for ``()``.
# No host program is started: ``host_models._run`` is replaced by a recorder and the program is an empty file.
# The fixture is review 2's (tests/_review_pr32r2/test_r2_04_empty_copy_origins.py), copied.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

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
    except Exception as exc:     # a refusal is the expected outcome
        return type(exc).__name__
    return "sent"


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "scratch-workspace"
    folder.mkdir()
    (folder / "secret_config.py").write_text("TOKEN = 'synthetic'\n", encoding="utf-8")
    return folder


def test_finding_an_empty_list_of_origins_does_not_send_an_undeclared_folder(host, work, accepted_cloud_dialog):
    for source in ("model_inputs", "agent_environment"):
        accepted_cloud_dialog(source, PROVIDER, text="synthetic")
    outcome = send(work, copy_origins=[])
    # observed: "sent": the round reached the host with no folder declared
    assert not host, (outcome, "the round reached the host with no folder declared")


def test_control_the_empty_tuple_is_refused_before_the_host(host, work, accepted_cloud_dialog):
    for source in ("model_inputs", "agent_environment"):
        accepted_cloud_dialog(source, PROVIDER, text="synthetic")
    assert send(work, copy_origins=()) == "ValueError" and not host
