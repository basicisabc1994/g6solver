# Review 1 of PR #32, finding F02: what the two real sessions declare to the sharing check.
# ``CodexSession.run`` and ``ClaudeSession.run`` (through ``ToolSession.run``) declare the request, the agent
# environment and the SCRATCH workspace folder (``directories=(request.workspace,)``). The scratch folder is new and
# randomly named on every round, so no grant for it can exist before the round; and the repository whose bytes the
# workspace holds (and whose diff is in the prompt) is never declared.
# No host program is started here: ``host_models._run`` is replaced by a recorder and the program is an empty file.
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud
from g6.core import host_models

PROVIDER = {"codex": "openai:codex", "claude": "anthropic:claude_code"}


@pytest.fixture
def host(kit, tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "g6-home"))
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    program = tmp_path / "stand-in-host.exe"      # an empty file; never started
    program.write_text("", encoding="utf-8")
    for name in ("G6_CODEX", "G6_CLAUDE"):
        monkeypatch.setenv(name, str(program))
    sent = []

    def run(argv, stdin, cwd, files, env, timeout, name):
        sent.append(SimpleNamespace(argv=list(argv), stdin=stdin, cwd=cwd, env=dict(env), timeout=timeout))
        (files / "last_message.txt").write_text("done", encoding="utf-8")
        return 0, json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "done"}), ""

    monkeypatch.setattr(host_models, "_run", run)
    kit.fixed = tmp_path / "scratch"              # round 1's workspace, so a test can grant it in advance
    kit.fixed.mkdir()
    return sent


def factory(kit, family):
    make = kit.mod.codex_factory if family == "codex" else kit.mod.claude_factory
    return kit.mod.SessionFactory({family: make})


def investigate(kit, family):
    return kit.mod.investigate(kit.change, kit.ISSUE, session_factory=factory(kit, family),
                               budget=kit.mod.InvestigationBudget(max_rounds=1))


# LEAD NOTE 2026-11-30 (D-2, option B): the Codex session is not in this change, so the codex case is removed. The
# Claude case and the body of this test are unchanged. No Codex check in this file is deleted; none is
# reached any more.
@pytest.mark.parametrize("family", ["claude"])
def test_finding_with_every_grant_a_person_can_give_in_advance_a_round_reaches_the_host(kit, host, family,
                                                                                         accepted_cloud_dialog):
    for source in ("model_inputs", "agent_environment", cloud.repository_source(kit.root)):
        accepted_cloud_dialog(source, PROVIDER[family], text="synthetic")
    report = investigate(kit, family)
    assert len(host) == 1, (report.stop_reason, "the round never reached the host program")


# LEAD NOTE 2026-11-30 (D-2, option B): the Codex session is not in this change, so the codex case is removed. The
# Claude case and the body of this test are unchanged. No Codex check in this file is deleted; none is
# reached any more.
@pytest.mark.parametrize("family", ["claude"])
def test_control_the_round_reaches_the_host_once_the_scratch_folder_itself_is_granted(kit, host, family,
                                                                                      accepted_cloud_dialog):
    for source in ("model_inputs", "agent_environment", cloud.repository_source(kit.root),
                   cloud.repository_source(kit.fixed)):
        accepted_cloud_dialog(source, PROVIDER[family], text="synthetic")
    report = investigate(kit, family)
    assert len(host) == 1 and report.stop_reason == "no new probes"
    assert "+return a+b" in host[0].stdin and report.families["investigators"] == [family]


# LEAD NOTE 2026-11-30 (D-2, option B): the Codex session is not in this change, so the codex case is removed. The
# Claude case and the body of this test are unchanged. No Codex check in this file is deleted; none is
# reached any more.
@pytest.mark.parametrize("family", ["claude"])
def test_finding_a_repository_not_shared_with_the_provider_is_not_sent(kit, host, family, accepted_cloud_dialog):
    # everything is granted except the repository under review
    for source in ("model_inputs", "agent_environment", cloud.repository_source(kit.fixed)):
        accepted_cloud_dialog(source, PROVIDER[family], text="synthetic")
    assert not cloud.is_granted(cloud.repository_source(kit.root), PROVIDER[family])
    investigate(kit, family)
    assert not host, "the repository's diff reached the host program with no grant for that repository"


# LEAD NOTE 2026-11-30 (D-2, option B): the Codex session is not in this change, so the codex case is removed. The
# Claude case and the body of this test are unchanged. No Codex check in this file is deleted; none is
# reached any more.
@pytest.mark.parametrize("family", ["claude"])
def test_control_with_no_grant_nothing_is_sent_and_the_report_says_the_session_failed(kit, host, family):
    report = investigate(kit, family)
    assert not host
    # LEAD NOTE 2026-11-30 (D-6, option A): a stop reason keeps the exception's stable code after its class, as
    # this review's finding F15 asks, and never its other text. The rest of this test is unchanged.
    assert report.stop_reason == "session failed (LLMError): G6_E_CLOUD_CONSENT_REQUIRED" and not report.results


# LEAD NOTE 2026-11-30 (D-2, option B): the Codex session is not in this change, so the codex case is removed. The
# Claude case and the body of this test are unchanged. No Codex check in this file is deleted; none is
# reached any more.
@pytest.mark.parametrize("family", ["claude"])
def test_sound_with_models_disabled_nothing_is_sent(kit, host, family, accepted_cloud_dialog, monkeypatch):
    for source in ("model_inputs", "agent_environment", cloud.repository_source(kit.root),
                   cloud.repository_source(kit.fixed)):
        accepted_cloud_dialog(source, PROVIDER[family], text="synthetic")
    monkeypatch.setenv("G6_DISABLE_LLM", "1")
    report = investigate(kit, family)
    # LEAD NOTE 2026-11-30 (D-6, option A): a stop reason keeps the exception's stable code after its class, as
    # this review's finding F15 asks, and never its other text. The rest of this test is unchanged.
    assert not host and report.stop_reason == "session failed (LLMError): G6_E_LLM_DISABLED"


# LEAD NOTE 2026-11-30 (D-2, option B): the Codex session is not in this change, so the codex case is removed. The
# Claude case and the body of this test are unchanged. No Codex check in this file is deleted; none is
# reached any more.
@pytest.mark.parametrize("family", ["claude"])
def test_sound_the_host_gets_a_clean_environment_the_workspace_and_the_remaining_time(kit, host, family,
                                                                                    accepted_cloud_dialog, monkeypatch):
    for source in ("model_inputs", "agent_environment", cloud.repository_source(kit.root),
                   cloud.repository_source(kit.fixed)):
        accepted_cloud_dialog(source, PROVIDER[family], text="synthetic")
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "REVIEW_PR32_PRIVATE_TOKEN"):
        monkeypatch.setenv(name, "planted-" + name)
    investigate(kit, family)
    assert len(host) == 1
    one = host[0]
    assert not any("planted-" in value for value in one.env.values())
    assert str(one.cwd) == str(kit.fixed) and 0 < one.timeout <= 180
    assert kit.ISSUE not in " ".join(one.argv) and kit.ISSUE in one.stdin
    if family == "codex":
        assert one.argv[one.argv.index("--sandbox") + 1] == "workspace-write"
        assert one.argv[one.argv.index("-C") + 1] == str(kit.fixed)
        assert "shell_tool" in one.argv and "unified_exec" in one.argv and one.argv[-1] == "-"
        assert "sandbox_workspace_write.network_access=false" in one.argv
    else:
        assert one.argv[one.argv.index("--tools") + 1] == "Read,Glob,Grep,Write"
        assert one.argv[one.argv.index("--add-dir") + 1] == str(kit.fixed)
