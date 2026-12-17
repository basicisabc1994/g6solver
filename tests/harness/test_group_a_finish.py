"""Typed completion state and policy disclosure on the merged completion path."""
from contextlib import nullcontext

from g6.core import cloud_consent as cloud
from g6.harness import completion_defaults as defaults
from g6.harness import completion_hook as hook
from g6.harness import completion_loop as loop


def test_blocking_off_keeps_the_completion_code(monkeypatch, tmp_path):
    monkeypatch.setattr(defaults, "blocking_enabled", lambda: False)
    original = loop.Step(loop.STOP, "report", loop.NO_CLEAN_REVIEW, ending="untested",
                         completion_digest="digest")
    result = defaults.stop_policy(tmp_path, original, said="")
    # LEAD NOTE 2026-12-18 R3: the base blocking-off reply clears its code.
    assert result.code == ""
    assert result.completion_digest == original.completion_digest
    assert "G6_LOOP_BLOCK=off" in result.text


def test_bound_policy_notice_survives_delivery(monkeypatch, tmp_path):
    binding = loop._task_binding(tmp_path, "task", "base")
    monkeypatch.setattr(loop, "_patch_now", lambda *args: "patch")
    step = loop.Step(loop.STOP, "report\n\nBlocking is off (G6_LOOP_BLOCK=off).",
                     loop.NO_CLEAN_REVIEW, ending="untested")
    record = {"completion": {"report": "report", "patch": "patch", "binding": binding},
              "policy_applied": True, "reply": loop._reply_fields(step)}
    got = loop.post_reply_identity(tmp_path, "base", {"task_binding": binding}, step, record=record)
    assert got.text == step.text
    assert got.code == loop.NO_CLEAN_REVIEW
    damaged = loop.records.unreadable("damaged", {})
    withheld = loop.Step(loop.STOP, note=damaged["stop"], code=loop.NO_CLEAN_REVIEW, ending="untested")
    assert loop.post_reply_identity(tmp_path, "base", damaged, withheld, record=record) == withheld
    assert loop.post_reply_identity(tmp_path, "base", damaged, step, record=record) == withheld
    monkeypatch.setattr(loop, "_held", lambda *args: nullcontext())
    monkeypatch.setattr(loop, "_finish_record", lambda *args: record)
    monkeypatch.setattr(loop, "_load", lambda *args, **kwargs: damaged)
    assert loop.delivery_reply(tmp_path, binding, step) == withheld


def test_optional_handoff_bookkeeping_accepts_missing_session_id(monkeypatch):
    monkeypatch.setattr(hook, "_hook_sequence", lambda *args: 0)
    monkeypatch.setattr(hook, "_retire_prompt_handoffs", lambda *args: False)
    monkeypatch.setattr(hook, "_on_stop", lambda *args, **kwargs: {"systemMessage": "prepared"})
    assert hook.on_stop({}) == {"systemMessage": "prepared"}


def test_damaged_state_precedes_an_unbound_finish_record(tmp_path):
    run = tmp_path / "run"
    loop._finish(run, {}, "OLD REPORT", ending="clean")
    binding = loop._task_binding(tmp_path, "task", "base")
    assert loop._load(run, binding=binding) == {"binding_refused": True}
    cloud.write_retained(run / "state.json", b"{}")
    state = loop._load(run, binding=binding)
    assert not loop.records.readable(state)
    assert state["code"] == loop.NO_CLEAN_REVIEW
    assert loop.source_refs(state) == (cloud.UNKNOWN,)
    assert "OLD REPORT" not in loop.read_report(run, state)


def test_new_prompt_does_not_route_an_unreadable_runs_finish(tmp_path, monkeypatch):
    asked = dict(repo=str(tmp_path), task="old task", base="base")
    ended = loop.records.unreadable("damaged", {})
    monkeypatch.setattr(hook, "folder", lambda *args: tmp_path / "session")
    monkeypatch.setattr(hook, "_here", lambda *args: (tmp_path, "base"))
    monkeypatch.setattr(hook, "_write_join_task", lambda *args, **kwargs: None)

    def stale_record(*args):
        raise AssertionError("an unreadable run must not supply a completion handoff")

    monkeypatch.setattr(loop, "_finish_record", stale_record)
    assert hook._again(dict(session_id="s1", cwd=str(tmp_path)), asked, ended, "new task")
    assert not (tmp_path / "session" / "prompt_handoffs.json").exists()
