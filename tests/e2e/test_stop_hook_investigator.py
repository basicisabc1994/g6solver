"""Real Stop entries and confined probes; scripted investigators never start a host.

Synthetic host replies exercise the existing consent store, never grant authority.
The operating-system tests skip with the product's boundary diagnostic.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, consent_callers as consent, keys
from g6.core.consent_declarations import model_sources
from g6.core.ledger import digest
from g6.core.llm import NoModel
from g6.harness import authority, completion_defaults as defaults
from g6.harness import completion_hook as hook, completion_loop as loop, investigator as inv
from g6.harness import patch_report, verification_proposer as proposer
from g6.workforce import receipt_store
from tests.e2e.test_stop_hook_defaults import grant
from tests.e2e.test_stop_hook_review_wiring import git

RULE = "Normalise every whitespace run"
TASK = RULE + "; example: 'a  b' -> 'a b'."
BASE = "def normalise(value):\n    return value\n"
PATCH = "def normalise(value):\n    return ' '.join(part for part in value.split(' ') if part)\n"
SOURCE = "from words import normalise\n\ndef test_rule():\n    assert normalise('a\\tb') == 'a b'\n"
PROBE = dict(id="rule", kind="symptom", path="tests/test_rule.py", quotes=[RULE],
             target="words:normalise", rationale="The example does not cover a tab.")


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("G6_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("G6_WORKFLOW_RECORD", "off")
    monkeypatch.delenv("G6_DISABLE_LLM", raising=False)
    settings, packs, chosen, budgets, given = {}, [], [], [], []
    monkeypatch.setattr(proposer, "default_caller", NoModel)
    monkeypatch.setattr(loop, "prepare", lambda *a: "")

    class ScriptedCaller(consent.CallerWrapper):
        """Stand in for the guarded completion, retaining real send-time admission."""
        timeout = 600

        def complete(self, system, user):
            provider = consent.destination(self.inner).provider
            with cloud.admission(provider, model_sources(), digest(dict(system=system, user=user)),
                                 calling_client=True):
                if system.startswith("G6_INVESTIGATOR_JSON"):
                    chosen.append("codex" if provider == "openai:codex" else "claude")
                    return json.dumps({"probes": [PROBE | {"source": SOURCE}]})
                packs.append(user)
                proof = re.search(r"review [0-9a-f]+", user)[0]
                return f"READ: {proof}\nRULE: whitespace\nVERDICT: none\nWHY: no additional finding"

    real_critic = defaults.default_critic

    def scripted_critic():
        caller = real_critic()
        return ScriptedCaller(caller) if caller is not None else None

    # Only discovery is stood in; no host completion or launcher is called.
    for kind in (defaults.host_models.ClaudeCodeCaller, defaults.host_models.CodexCaller):
        monkeypatch.setattr(kind, "locate", lambda self: "offline-caller")
    monkeypatch.setattr(defaults, "default_critic", scripted_critic)
    monkeypatch.setattr(keys, "read", lambda: settings.copy())
    monkeypatch.setenv("G6_CLAUDE", r"C:\nonexistent\g6-no-host.exe")
    monkeypatch.setenv("G6_CODEX", r"C:\nonexistent\g6-no-host.exe")
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "words.py").write_text(BASE, encoding="utf-8")
    (repo / "test_words.py").write_text(
        "from words import normalise\n\ndef test_example():\n    assert normalise('a  b') == 'a b'\n",
        encoding="utf-8")
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    event = dict(session_id="investigator", cwd=str(repo), prompt=TASK)
    real_investigate, real_review = inv.investigate, loop.review_patch

    def investigate(*args, **kwargs):
        budgets.append(kwargs["budget"])
        return real_investigate(*args, **kwargs)

    def review(*args, **kwargs):
        given.append(kwargs.get("investigation"))
        if given[-1] is not None:
            value = given[-1].model_copy(update={"classes_path": state.classes})
            if state.mismatch:
                value = value.model_copy(update={"patch_digest": "f" * 64})
            kwargs["investigation"] = value
        return real_review(*args, **kwargs)

    monkeypatch.setattr(inv, "investigate", investigate)
    monkeypatch.setattr(loop, "review_patch", review)
    state = SimpleNamespace(repo=repo, dialogs=[], event=event, settings=settings, packs=packs, chosen=chosen,
                            budgets=budgets, given=given, classes=None, mismatch=False)
    state.grant = lambda provider, action="accept": grant(state, provider, action)

    def run(client="claude", *, shared=True, disabled=False):
        provider = "anthropic:claude_code" if client == "claude" else "openai:codex"
        hook.on_prompt(event, client=client)
        if shared:
            state.grant(defaults.other_provider(provider))
        if disabled:
            settings["G6_LLM_PROVIDER"] = "none"
        (repo / "words.py").write_text(PATCH, encoding="utf-8")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "wrong patch")
        reply = hook.on_stop({**event, "hook_event_name": "Stop", "stop_hook_active": False},
                             client=client, provider=provider)
        saved = loop._load(hook.current(event["session_id"], hook._task(hook.folder(event["session_id"]))))
        state.saved = saved
        return reply, saved["final_assessment"]

    state.run = run
    state.boundary = proposer.boundary(repo)
    return state


@pytest.fixture
def boundary(world):
    if world.boundary:
        pytest.skip(world.boundary)


@pytest.mark.usefixtures("boundary")
@pytest.mark.parametrize("client,family", [("claude", "codex"), ("codex", "claude")])
def test_stop_investigates_with_other_family_and_shows_both_runs(world, client, family):
    reply, assessment = world.run(client)
    assert world.chosen == [family]
    note = assessment["completion"]["investigated"]
    assert note["families"]["investigators"] == [family]
    assert note["runs_used"] == 2
    result = note["results"][0]
    assert result["base"] == result["patch"] == "failed"
    assert result["probe"] == PROBE
    assert all(result["receipts"].values())
    provider = "openai:codex" if family == "codex" else "anthropic:claude_code"
    sends = [row for row in cloud.disclosures() if row["provider"] == provider]
    assert len(sends) >= 2  # investigator, then critic; both actually admitted by the real store
    assert all(source["basis"] == "grant" for row in sends for source in row["sources"])
    scopes = {source["source"] for source in sends[0]["sources"]}
    repository = cloud.repository_source(world.repo)
    assert {repository, "review-task:" + repository.split(":", 1)[1], "model_inputs"} <= scopes
    assert "agent_environment" not in scopes and "unrecorded" not in scopes
    text = reply.get("systemMessage", "") + reply.get("reason", "")
    assert "## Investigated" in text and "base failed" in text and "patch failed" in text
    assert "python -m pytest tests/test_rule.py" in text
    assert "cannot browse the repository" in text
    # PROPOSED LEAD NOTE 2026-12-06: f7639fc9 (one card) a Stop whose loop reviewed shows the loop's card,
    # card(assessment, loop), read from the loop's own record, in place of the review's; the saved assessment's card is
    # the review's. 754ac765 never ran this confined case (Windows skips it), so the review's card was never compared.
    shown = patch_report.card(assessment, {"workflow_evidence": world.saved["workflow_evidence"],
                                           "left": world.saved.get("left", "")})
    assert all(line in text for line in patch_report.card_lines(shown))
    assert text.count("- **Checked:**") == 1
    assert reply.get("decision") != "block"  # default classes are not admitted


@pytest.mark.parametrize("mode", ["missing", "no", "disabled"])
def test_stop_names_why_investigator_was_not_sent_and_how_to_enable(world, mode):
    if mode == "no":
        # LEAD NOTE 2026-12-04 (wave 3): request_grant opens no dialog for a scope already granted (it returns
        # "granted"), so granting first meant the decline was never asked and the grant stood. The person's "no" is
        # recorded by declining the one dialog.
        world.grant("openai:codex", "decline")
    reply, assessment = world.run(shared=False, disabled=mode == "disabled")
    assert world.chosen == [] and world.packs == []
    note = assessment["completion"]["investigated"]
    assert note["rounds"] == note["runs_used"] == 0
    assert note["families"]["intended"] == "codex"
    text = reply.get("systemMessage", "") + reply.get("reason", "")
    assert "Investigator did not run" in text
    assert "g6_cloud_grant" in text if mode != "disabled" else "model settings" in text
    assert not any(row["provider"] == "openai:codex" for row in cloud.disclosures())


@pytest.mark.usefixtures("boundary")
@pytest.mark.parametrize("admitted,mismatch,blocks", [(True, False, True), (False, False, False), (True, True, False)])
def test_stop_binds_own_run_digests_and_only_admitted_matching_readings_block(world, tmp_path,
                                                                          admitted, mismatch, blocks):
    classes = tmp_path / "classes.json"
    classes.write_text(json.dumps([dict(**{"class": "symptom"}, false_alarms=0, n=100,
        wilson_95_upper=authority.wilson_upper(0, 100), calibration_digest="a" * 64, date="2026-12-03")]
        if admitted else []), encoding="utf-8")
    world.classes, world.mismatch = classes, mismatch
    reply, assessment = world.run()
    evidence = world.given[-1]
    assert isinstance(evidence, authority.Investigation)
    for side in ("base", "patch"):
        ident = evidence.results[0].result["receipts"][side]
        status, body = receipt_store.check(ident, artifact_digest=getattr(evidence, side + "_digest"))
        assert status == receipt_store.MATCHED
        assert body["source_before"] == getattr(evidence, side + "_digest")
    assert (reply.get("decision") == "block") == blocks
    assert assessment["outcome"] == ("defect_detected" if blocks else "insufficient_evidence")
    if blocks:
        assert "Reproduce:" in reply["reason"] and "tests/test_rule.py" in reply["reason"]


@pytest.mark.usefixtures("boundary")
def test_critic_starts_with_untrusted_reproduction_and_budget_is_bounded(world):
    _, assessment = world.run()
    pack = world.packs[0]
    assert pack.index("Untrusted reproduction data") < pack.index("issue.txt:")
    assert "Judge from these reproductions first" in pack
    assert all(word in pack for word in ("tests/test_rule.py", "failed", "receipts"))
    data = json.loads(pack.split("\n", 2)[2].split("\n\nissue.txt:")[0])
    assert SOURCE in data["sources"].values()
    budget = world.budgets[0]
    assert budget.deadline is not None and 0 < budget.wall_s <= loop.REVIEW_S / 3
    assert assessment["completion"]["investigated"]["not_reached"]


@pytest.mark.usefixtures("boundary")
def test_investigator_exhaustion_leaves_time_for_final_review(world, monkeypatch):
    def expired(*args, **kwargs):
        world.budgets.append(kwargs["budget"])
        return inv.InvestigationReport(stop_reason="wall-clock limit", not_reached=["could not reproduce"])
    monkeypatch.setattr(inv, "investigate", expired)
    reply, assessment = world.run()
    assert "outcome" in assessment  # the ordinary review completes after the exhausted investigation
    assert "could not reproduce" in reply["systemMessage"]
    assert "wall-clock limit" in reply["systemMessage"]


def test_non_stop_final_review_does_not_run_or_add_investigator(world, monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("non-Stop review launched investigator")
    monkeypatch.setattr(inv, "investigate", forbidden)
    loop._final_review(world.repo, TASK, "HEAD")
    assert world.given == [None]


def test_mcp_review_worker_does_not_run_or_add_investigator(world, monkeypatch):
    from g6.mcp import behaviour
    def forbidden(*a, **kw):
        pytest.fail("MCP review launched investigator")
    monkeypatch.setattr(inv, "investigate", forbidden)
    reply = behaviour.reviewed(loop.review_patch, str(world.repo), TASK, requirements=[], base="HEAD",
                                llm=NoModel(), search={"propose": False})
    assert world.given == [None]
    assert "Investigated" not in reply["assessment"]["report"]
    assert "investigated" not in reply["assessment"]["completion"]
