# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair 3: one Stop error policy, committed outcomes and confirmed decisions.

The failures these cases detect are sticky unrelated errors, cleanup before the
reply, and spending a continuation without a stored decision.
"""
import ast
import inspect
import threading

import pytest

from g6.harness import completion_loop as loop, control, question_transport as qt
from g6.harness.workflow.typed_writer import WriteResult
from tests.harness.test_control_review import TASK
from tests.harness.test_stop_ask import Respondent
from tests.harness.test_stop_ask_fu import pending_stop
from tests.harness.test_stop_ask_fu3_repair3 import attributed_sink, real_sink  # noqa: F401
from tests.harness.test_stop_ask_fu4_repair1 import ordinary
from tests.harness.test_stop_ask_fu4_repair2 import OLD, spent
from tests.harness.test_stop_ask_repair3 import sink  # noqa: F401

ERRORS = [qt.RecoveryRefused, RuntimeError, ValueError, OSError, qt.RecoveryUnknown]
SITES = ["load", "gate", "inventory", "admission", "ask", "decision", "decision-save", "advance"]


@pytest.fixture(autouse=True)
def cleanup():
    yield
    qt.mount(None)


@pytest.mark.parametrize("error,want", [(qt.RecoveryRefused, "question_recovery_refused"),
                                      (RuntimeError, "stop_step_error"), (ValueError, "stop_step_error"),
                                      (OSError, "question_recovery_unknown"),
                                      (qt.RecoveryUnknown, "question_recovery_unknown")])
@pytest.mark.parametrize("site", SITES + ["finish", "cleanup"])
def test_one_classification_table(error, want, site):
    if site == "advance" and error is OSError:
        want = "stop_step_error"  # An unrelated review error is not recovery I/O.
    assert control._stop_error(error("injected"), review=site == "advance") == want
    assert control._stop_error(error("injected"), committed=True) == ""


@pytest.mark.parametrize("flags", [{"corrupt": True}, {"exhausted": True}])
def test_only_confirmed_corruption_or_exhaustion_adds_a_definitive_case(flags):
    assert control._stop_error(RuntimeError("unrelated"), **flags) == "question_recovery_refused"


def test_every_stop_error_site_reaches_the_single_table():
    """A second independent classification at any envelope must fail this check."""
    nodes = {}
    for module in (control, loop, qt):
        tree = ast.parse(inspect.getsource(module))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                nodes.setdefault(node.name, node)  # control._load is the Stop state reader, not loop._load.

    def reaches(name, seen):
        if name == "_stop_error":
            return True
        if name in seen or name not in nodes:
            return False
        seen = seen | {name}
        calls = [n.func for n in ast.walk(nodes[name]) if isinstance(n, ast.Call)]
        return any(reaches(n.id if isinstance(n, ast.Name) else n.attr, seen)
                   for n in calls if isinstance(n, (ast.Name, ast.Attribute)))

    for name in ("_load", "_recovery_failure", "_recovery_step", "_question_recovery_refused",
                 "_question_recovery_check", "stop_or_ask", "finish", "_finish_decision", "_dispatch", "advance"):
        assert reaches(name, set()), name


@pytest.mark.parametrize("data", [b"{", b'{"used":true}', b" " * (qt.MAX_EVIDENCE_BYTES + 1)])
def test_corrupt_load_is_definitive_and_preserves_bytes(tmp_path, monkeypatch, data):
    ordinary(tmp_path, monkeypatch)
    target = tmp_path / control.STATE
    target.write_bytes(data)
    real, reached = control._stop_error, []

    def classify(error, **flags):
        if flags.get("corrupt"):
            reached.append(True)
        return real(error, **flags)

    monkeypatch.setattr(control, "_stop_error", classify)
    result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert reached
    assert (result.action, result.code) == (loop.STOP, "question_recovery_refused")
    assert "archive the session" in result.note.lower()
    assert target.read_bytes() == data


@pytest.mark.parametrize("error", ERRORS)
@pytest.mark.parametrize("site", SITES)
def test_stop_sites_use_table_without_spending(tmp_path, attributed_sink, monkeypatch, site, error):
    boundary, rows = attributed_sink
    qt.mount(Respondent(qt.Reply("not_stated")))
    pending_stop(tmp_path, boundary, monkeypatch)
    if site in ("inventory", "advance"):
        ordinary(tmp_path, monkeypatch)
    if site == "gate":
        status = control.RECOVERY_REFUSED if error in (RuntimeError, ValueError) else control.RECOVERY_UNKNOWN
        control._save(tmp_path, {"used": 0, "status": status})
    reached = []

    def fail(*args, **kwargs):
        reached.append(site)
        raise error("injected")

    with monkeypatch.context() as cut:
        if site in ("load", "ask", "gate"):
            cut.setattr(control, {"load": "_load", "ask": "_ask", "gate": "_question_recovery_refused"}[site], fail)
        elif site == "advance":
            cut.setattr(loop, "_advance", fail)
        elif site == "decision":
            cut.setattr(control.control_data, "write_decision", fail)
        elif site == "decision-save":
            real = control._save

            def save(folder, state, **kwargs):
                if state.get("status") == "consumed":
                    fail()
                return real(folder, state, **kwargs)

            cut.setattr(control, "_save", save)
        else:
            real = qt.owned_by

            def gate(action, *args):
                if ((site == "inventory" and action == "inventory")
                        or (site == "admission" and isinstance(action, tuple) and action[:2] == ("intent", "admit"))):
                    fail()
                return real(action, *args)

            cut.setattr(qt, "owned_by", gate)
        result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert reached
    want = ("question_recovery_refused" if error is qt.RecoveryRefused else
            "question_recovery_unknown" if error in (OSError, qt.RecoveryUnknown) and not (
                site == "advance" and error is OSError) else "stop_step_error")
    assert (result.action, result.code) == (loop.STOP, want)
    assert spent(tmp_path, rows) == (0, 0, [])
    if error in (RuntimeError, ValueError):
        assert control._load(tmp_path).get("status") not in (control.RECOVERY_UNKNOWN, control.RECOVERY_REFUSED) or site == "gate"
    ordinary(tmp_path, monkeypatch)
    following = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    if site in ("decision", "decision-save") and error is qt.RecoveryRefused:
        # Lead ruling: a definitive refusal is sticky until the operator reconciles
        # (control._stop_error table; completion_loop.advance's status gate).
        assert (following.action, following.code) == (loop.STOP, control.RECOVERY_REFUSED)
        assert following.note == control._stop_note(control.RECOVERY_REFUSED)
        assert "archive the session" in following.note.lower()
        assert control._load(tmp_path).get("status") == control.RECOVERY_REFUSED
        assert spent(tmp_path, rows) == (0, 0, [])
        assert not [r for r in rows if r.kind == "control_decision"]
    else:
        assert following.code == ""


@pytest.mark.parametrize("error", ERRORS)
@pytest.mark.parametrize("started,fault", [(started, fault) for started in (False, True)
                                         for fault in ("state-write", "intent-write", "clean", "backup-delete",
                                                       "marker-delete", "intent-delete")
                                         if not (started and fault == "intent-write")])
def test_post_spend_cleanup_preserves_outcome_and_answer(
        tmp_path, attributed_sink, monkeypatch, error, fault, started):
    boundary, rows = attributed_sink
    (tmp_path / qt.SLOTS).write_bytes(OLD)
    respondent = Respondent(qt.Reply("answered", b"The fixture is intended."))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real_gate, real_clean = qt.owned_by, qt._clean_start
    failed, after_worker = [], []

    def no_worker(worker):
        after_worker.append(True)
        raise RuntimeError("worker unavailable")

    def fail_once():
        if not failed:
            failed.append(fault)
            if started:
                assert [r.kind for r in rows].count("question_received") == 1
            raise error("cleanup failure")

    def gate(action, *args):
        post = (started and any(r.kind == "question_received" for r in rows)) or after_worker
        if post and isinstance(action, tuple) and fault == f"{action[0]}-{action[1]}":
            fail_once()
        return real_gate(action, *args)

    def clean(path, intent):
        if fault == "clean":
            fail_once()
        return real_clean(path, intent)

    with monkeypatch.context() as cut:
        cut.setattr(qt, "owned_by", gate)
        cut.setattr(qt, "_clean_start", clean)
        if not started:
            cut.setattr(threading.Thread, "start", no_worker)
        first = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert failed
    assert (first.action, first.code) == (loop.CONTINUE, "")
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
    assert control._load(tmp_path)["status"] == "consumed"
    assert control._load(tmp_path).get("cleanup_error")
    assert [r.kind for r in rows].count("question_received") == int(started)
    ordinary(tmp_path, monkeypatch)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert not (tmp_path / (qt.SLOTS + ".intent")).exists()
    assert not control._load(tmp_path).get("cleanup_error")
    assert spent(tmp_path, rows) == (1, 1, [("ask", 1)])
    assert len(respondent.calls) == int(started)
    assert [r.kind for r in rows].count("question_received") == int(started)
    if started:
        assert qt._slots(tmp_path)["pending"]["answer_event"]
    else:
        assert (tmp_path / qt.SLOTS).read_bytes() == OLD


@pytest.mark.parametrize("failure,want", [("missing", "question_recovery_unknown"),
                                        ("ghost", "question_recovery_unknown"),
                                        (OSError, "question_recovery_unknown"),
                                        (RuntimeError, "stop_step_error")])
def test_unconfirmed_decision_spends_nothing_then_success_spends_once(tmp_path, real_sink, monkeypatch, failure, want):
    boundary, events = real_sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)

    def unstored(*args, **kwargs):
        if isinstance(failure, type):
            raise failure("write failed")
        return WriteResult("written", "a" * 64) if failure == "ghost" else WriteResult("missing")

    with monkeypatch.context() as cut:
        cut.setattr(control.control_data, "write_decision", unstored)
        result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert (result.action, result.code) == (loop.STOP, want)
    assert spent(tmp_path, events()) == (0, 0, [])
    assert not respondent.calls
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).action == loop.CONTINUE
    assert spent(tmp_path, events()) == (1, 1, [("ask", 1)])
    assert len(respondent.calls) == 1


@pytest.mark.parametrize("error", [RuntimeError, OSError])
def test_confirmed_decision_ack_error_keeps_continue(tmp_path, real_sink, monkeypatch, error):
    boundary, events = real_sink
    respondent = Respondent(qt.Reply("not_stated"))
    qt.mount(respondent)
    pending_stop(tmp_path, boundary, monkeypatch)
    real, failed = control._save, []

    def save(folder, state, **kwargs):
        if state.get("decision_event") and not failed:
            failed.append(True)
            raise error("decision acknowledgement failed")
        return real(folder, state, **kwargs)

    with monkeypatch.context() as cut:
        cut.setattr(control, "_save", save)
        result = loop.advance(tmp_path, TASK, "HEAD", tmp_path)
    assert failed
    assert (result.action, result.code) == (loop.CONTINUE, "")
    assert spent(tmp_path, events()) == (1, 1, [("ask", 1)])
    assert control._load(tmp_path)["cleanup_error"]
    ordinary(tmp_path, monkeypatch)
    assert loop.advance(tmp_path, TASK, "HEAD", tmp_path).code == ""
    assert not control._load(tmp_path).get("cleanup_error")
    assert spent(tmp_path, events()) == (1, 1, [("ask", 1)])
    assert len(respondent.calls) == 1
