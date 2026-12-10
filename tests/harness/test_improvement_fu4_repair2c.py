# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: F811
"""Repair-2 completion: explicit absence, truthful refusals and fresh approval reads."""
import ast
import errno
import json
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from g6.core.ledger import LedgerCorrupt, digest
from g6.harness.workflow import _session_locks, _store, policy, session_store as ss, typed_writer as tw
from tests.harness import test_improvement as T
from tests.harness.test_improvement import session  # noqa: F401
from tests.harness.test_improvement_fu4_repair2 import (
    SESSION, record,  # noqa: F401
    test_post_reservation_chain_absence_or_unknown_keeps_truthful_position as chain_refusal,
    test_withdrawal_preserves_a_later_writer_and_subtracts_only_its_charge as later_writer,
)
from tests.workflow.kit import OTHER_TASK, TASK, event
from tests.workflow.test_session_store import (
    accounting, body, deletion_disk, disk_stat,  # noqa: F401
    test_rl_h_three_pass_bound as three_pass_bound,
    test_session_relisting_failure_keeps_progress_already_removed as relisting_progress,
)
from tests.workflow.test_typed_writer_units import memory_writer  # noqa: F401
from tests.workflow.w5_contract_fixture import sample


@pytest.mark.parametrize("operation", ["append", "withdraw"])
@pytest.mark.parametrize("code", [errno.ENOENT, errno.ENOTDIR, errno.EACCES, errno.EBUSY])
@pytest.mark.parametrize("suffix", [policy.SESSION_STATE, policy.SESSION_SUFFIX, policy.SESSION_ACCOUNTING])
def test_session_existence_uses_lstat_and_never_publishes_unknown(monkeypatch, operation, code, suffix):
    """Replacing explicit lstat with lexists loses unknown errors and the injected name's identity."""
    index = Path("session-probe") / (SESSION + policy.SESSION_STATE)
    chain = Path("absent-run.jsonl")
    target = index.with_name(SESSION + suffix)
    seen, publications = [], []
    state = dict(schema=ss.SESSION_SCHEMA, session_id=SESSION, current_task=TASK, next_seq=2, closed=False)
    usage = dict(schema=ss.ACCOUNTING_SCHEMA, session_id=SESSION, event_count=2, new_bytes=200, runs=[])
    own = event("b" * 32, "hook_observed", data={**sample("hook_observed"), "session_id": SESSION, "seq": 1})

    class Probe:
        def lstat(self, path):
            seen.append(path)
            raise OSError(code if path == target else errno.ENOENT, "injected name probe")

        @property
        def path(self):
            raise AssertionError("lexists cannot distinguish absence from an unreadable name")

    monkeypatch.setattr(tw, "os", Probe())
    monkeypatch.setattr(tw, "_locked", lambda path: nullcontext())
    monkeypatch.setattr(tw, "session_path", lambda *args: index)
    monkeypatch.setattr(tw, "load_session", lambda *args: dict(state))
    monkeypatch.setattr(tw, "load_accounting", lambda *args: dict(usage))
    monkeypatch.setattr(tw, "_new_bytes", lambda *args: 100)
    monkeypatch.setattr(tw, "write_state", lambda *args, **kwargs: publications.append(args))
    monkeypatch.setattr(tw, "reserve_sequence", lambda *args, **kwargs: publications.append("reserve"))
    held = SimpleNamespace(run_chain=lambda *args: SimpleNamespace(path=chain))

    def attempt():
        if operation == "append":
            # LEAD NOTE 2026-12-10 (w4c fu4 r2c step 2, ruling P2): input only. A candidate_approval with hook data
            # fails typed construction before _append is called; valid approval data reaches the session-name probe.
            # The outcome asserts are unchanged.
            approval = replace(own, kind="candidate_approval", data={
                **sample("candidate_approval"), "session_id": SESSION, "seq": 1, "approval_sha256": "c" * 64})
            tw._append(held, approval, dict(usage), [])
        else:
            assert tw._withdraw_reservation(held, own, state, usage)

    if code in (errno.EACCES, errno.EBUSY):
        with pytest.raises(_store.RecordUnreadable) as error:
            attempt()
        assert error.value.code == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    elif operation == "withdraw":
        attempt()
    else:
        # All session names are proven absent; stop before the approval's own admission/append.
        class AbsentObserved(BaseException):
            pass

        def admitted(path):
            raise AbsentObserved()

        monkeypatch.setattr(tw, "admit", admitted)
        with pytest.raises(AbsentObserved):
            attempt()
    assert target in seen
    assert publications == []
    assert state["next_seq"] == usage["event_count"] == 2


@pytest.mark.parametrize("form", ["enoent", "enotdir", "dangling", "directory", "fifo", "stat_missing"])
def test_chain_refusals_keep_their_coded_envelope(record, monkeypatch, form):
    chain_refusal(record, monkeypatch, form)


@pytest.mark.parametrize("change", ["bind", "append", "close"])
def test_later_writers_survive_withdrawal_without_internal_error(record, monkeypatch, change):
    later_writer(record, monkeypatch, change)


@pytest.mark.parametrize("matches_session", [False, True])
def test_replacement_task_needs_current_event_evidence_not_old_accounting(deletion_disk, monkeypatch,
                                                                        matches_session):
    d = deletion_disk
    d.files.pop(str(d.run_file))
    d.files[str(d.other_file)] = b"retained run"
    session_id = "a" * 64  # The real deletion_disk seam's session.
    current_usage = {**accounting(), "event_count": 7, "new_bytes": 4321}
    d.files[str(d.index)] = json.dumps({**body(), "next_seq": 7}).encode()
    d.files[str(d.usage)] = json.dumps(current_usage).encode()
    prior = {**accounting(), "runs": [[OTHER_TASK, int(d.other_run, 16)]], "new_bytes": 99}
    retained = event(d.other_run, "hook_observed", task=OTHER_TASK, data={
        **sample("hook_observed"), "session_id": session_id if matches_session else "f" * 64})
    def retained_events(**kwargs):
        assert ss.session_path(d.record, session_id) not in _session_locks._locks.get()
        return (retained,)

    monkeypatch.setattr(d.record, "events", retained_events)
    monkeypatch.setattr(tw, "session_path", ss.session_path)
    monkeypatch.setattr(tw, "load_session", ss.load_session)
    monkeypatch.setattr(tw, "load_accounting", ss.load_accounting)
    monkeypatch.setattr(tw, "_locked", d.lc._locked)
    monkeypatch.setattr(ss, "_replace", _store._replace)
    disk_stat(monkeypatch, d)
    own = event(d.run, "hook_observed", data={**sample("hook_observed"), "seq": 7})
    assert tw._withdraw_reservation(d.record, own, body(), prior)
    document = json.loads(d.files[str(d.index.with_name(session_id + policy.SESSION_STATE))])
    assert document["index"]["current_task"] == (OTHER_TASK if matches_session else TASK)
    assert document["index"]["next_seq"] == 7
    assert document["accounting"] == {**current_usage, "runs": []}


def test_session_relisting_retains_exact_partial_progress(deletion_disk, monkeypatch):
    relisting_progress(deletion_disk, monkeypatch)


def test_session_deletion_still_has_three_passes(deletion_disk, monkeypatch):
    three_pass_bound(deletion_disk, monkeypatch)


# LEAD NOTE 2026-12-10 (w4c fu4 r2c, ruling R3 limit): G6 records, but does not authenticate, who approved (a
# recorded name is not an authenticated identity). The local store belongs to the same user, so a same-user process
# writing the ledger directly can always forge a receipt; a trusted dialog witness needs signing outside the user's
# reach, which is not in 0.5.0. Strict xfail: if it ever passes, the limit is closed and the marker must go.
SAME_USER_RECEIPT = pytest.mark.xfail(strict=True, reason=(
    "known limit (RELEASE_LIMITS_050, w4c-fu4): a process running as the same user can write an approval receipt "
    "directly into the local ledger; G6 records, but cannot authenticate, who approved"))


@SAME_USER_RECEIPT
@pytest.mark.parametrize("receipt_session", ["agent", "reviewer"])
def test_receipt_without_dialog_is_invalid_and_coded(session, receipt_session):
    s = session
    harness, _ = T.enrol(s.imp)
    _, gated = T.drafted(s, harness)
    decision_id = gated.detail["decision_digest"]
    decision, _ = harness._recorded("decision", decision_id)
    body = dict(method="mcp-elicitation", identity_authenticated=False, decision_digest=decision_id,
                candidate_digest=decision.candidate_digest, proposal_digest=decision.proposal_digest,
                session=receipt_session, accepted_by="Ada")
    harness.ledger.append("client_consent", digest(body), body)
    harness.activate(decision_id, accepted_by="Ada", candidate_digest=decision.candidate_digest)
    got = s.imp.approve(decision_id, frame=s.frame, harness=harness)
    assert got.status == "invalid"
    assert got.detail["code"] == "G6_E_CONSENT_NO_DIALOG"
    assert not s.imp._of(s.imp._State().rows(), "approval", result="approved")
    assert T.typed(s, "candidate_approval")[-1].data["actor"] == "none"



# LEAD NOTE 2026-12-10 (w4c fu4 r2c, ruling R3 limit): the limit above is a same-user process writing the ledger
# directly. This node proves the other half: no G6 code path records a person's approval without a dialog result.
def _calls_in_functions(tree):
    """(qualified function name, call node) for every call inside a function or method."""
    out = []

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
                if not isinstance(child, ast.ClassDef):
                    out.extend((name, call, child) for call in ast.walk(child) if isinstance(call, ast.Call))
                visit(child, name + ".")
    visit(tree, "")
    return out


def _approval_receipt_sites():
    import g6

    root = Path(g6.__file__).parent
    receipts, approvals, callers = set(), set(), []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root.parent).as_posix()
        tree = ast.parse(path.read_bytes(), rel)
        for name, call, func in _calls_in_functions(tree):
            texts = [a.value for a in call.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if isinstance(call.func, ast.Attribute) and call.func.attr == "append" and "client_consent" in texts:
                receipts.add((rel, name))
            if "candidate_approval" in texts:
                approvals.add((rel, name))
            if isinstance(call.func, ast.Attribute) and call.func.attr == "approve" \
                    and any(k.arg == "answer" for k in call.keywords):
                callers.append((rel, name, call, func))
    return receipts, approvals, callers


def test_every_approval_receipt_writer_requires_the_dialog_answer(session):
    receipts, approvals, callers = _approval_receipt_sites()
    # The one writer of the approval receipt, and the one writer of candidate_approval (actor "person" only with
    # that receipt, improvement.approve).
    assert receipts == {("g6/metaharness/surface.py", "Surface.approve")}
    assert approvals == {("g6/harness/improvement.py", "approve")}
    # Every G6 caller of Surface.approve passes the answer of the client's dialog, after checking it was accepted.
    assert callers and {rel for rel, _, _, _ in callers} == {"g6/mcp/__init__.py"}, callers
    for rel, name, call, func in callers:
        answer = next(k.value for k in call.keywords if k.arg == "answer")
        assert isinstance(answer, ast.Attribute) and answer.attr == "answer" and isinstance(answer.value, ast.Name), \
            (rel, name)
        held = answer.value.id
        bound = [n for n in ast.walk(func) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == held for t in n.targets)]
        assert bound and all(isinstance(n.value, ast.Await) and isinstance(n.value.value, ast.Call)
                             and getattr(n.value.value.func, "id", "") == "request_consent" for n in bound), (rel, name)
        checked = [n for n in ast.walk(func) if isinstance(n, ast.If) and n.lineno < call.lineno
                   and any(isinstance(c, ast.Attribute) and c.attr == "status" and getattr(c.value, "id", "") == held
                           for c in ast.walk(n.test))]
        assert checked, (rel, name)
    # The receipt writer itself refuses without a dialog answer and records nothing.
    s = session
    harness, made = T.enrol(s.imp)
    _, gated = T.drafted(s, harness)
    decision_id = gated.detail["decision_digest"]
    for answer in (None, "", "   "):
        got = T.surface(s.imp, made).approve(s.imp.WORKFLOW, decision_id, session="reviewer", answer=answer)
        assert got["code"] == "G6_E_META_APPROVAL_REQUIRED", got
    assert not list(harness.ledger.rows("client_consent"))
    got = s.imp.approve(decision_id, frame=s.frame, harness=harness)
    assert got.status != "approved"
    assert T.typed(s, "candidate_approval")[-1].data["actor"] == "none"


# LEAD NOTE 2026-12-10 (w4c fu4 review 2 (h), repair 3 ruling): the guard above checks the current writer's shape.
# This node fails if ANY new writer of approval receipts appears anywhere: every "client_consent" string in G6's
# modules is in an allowed function, and every append into the metaharness ledger names its kind as a literal or a
# constant that is not the receipt kind (MetaHarness._keep's callers likewise).
ALLOWED_RECEIPT_TEXT = {("g6/harness/improvement.py", "_consent"), ("g6/harness/improvement.py", "activate"),
                        ("g6/metaharness/store.py", "RunLedger._rules"), ("g6/metaharness/surface.py", "Surface.approve")}


def _scoped_nodes(tree):
    """(qualified scope name, node) for every node, the scope being the innermost class/function path."""
    out = []

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            name = prefix
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}."
            out.append((prefix.rstrip("."), child))
            visit(child, name)
    visit(tree, "")
    return out


def test_no_new_approval_receipt_writer_anywhere():
    import g6

    root = Path(g6.__file__).parent
    texts, unresolved, keep_kinds = set(), [], []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root.parent).as_posix()
        tree = ast.parse(path.read_bytes(), rel)
        constants = {t.id: n.value.value for n in tree.body if isinstance(n, ast.Assign)
                     and isinstance(n.value, ast.Constant) for t in n.targets if isinstance(t, ast.Name)}
        for scope, node in _scoped_nodes(tree):
            if isinstance(node, ast.Constant) and node.value == "client_consent":
                texts.add((rel, scope))
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr == "_keep" and rel.startswith("g6/metaharness/") and len(node.args) == 3:  # MetaHarness._keep
                kind = node.args[0] if node.args else None
                keep_kinds.append((rel, scope, kind.value if isinstance(kind, ast.Constant) else None))
            if (node.func.attr == "append" and rel.startswith("g6/metaharness/")
                    and "ledger" in ast.unparse(node.func.value).lower() and node.args):
                kind = node.args[0]
                if isinstance(kind, ast.Constant):
                    value = kind.value
                elif isinstance(kind, ast.Name) and kind.id in constants:
                    value = constants[kind.id]
                elif (rel, scope, ast.unparse(kind)) == ("g6/metaharness/api.py", "MetaHarness._keep", "kind"):
                    continue  # checked through its callers below
                else:
                    unresolved.append((rel, scope, ast.unparse(kind)))
                    continue
                if value == "client_consent":
                    assert (rel, scope) == ("g6/metaharness/surface.py", "Surface.approve"), (rel, scope)
    assert texts == ALLOWED_RECEIPT_TEXT, texts ^ ALLOWED_RECEIPT_TEXT
    assert unresolved == [], unresolved
    assert keep_kinds and all(kind is not None and kind != "client_consent" for _, _, kind in keep_kinds), keep_kinds

def test_corrupt_reload_is_closed_coded_and_releases_state_mutex(session, monkeypatch):
    s = session
    harness, made = T.enrol(s.imp)
    _, gated = T.drafted(s, harness)
    decision = gated.detail["decision_digest"]
    assert T.person_approves(s.imp, made, decision)["code"] == "G6_E_META_ACTIVATED"
    writing = s.imp._State.writing
    locked = []

    @contextmanager
    def writing_state(state):
        with writing(state) as ledger:
            locked.append(True)
            try:
                yield ledger
            finally:
                locked.pop()

    reload = harness.store._chain.reload

    def corrupt():
        if locked:
            raise LedgerCorrupt("injected reload corruption")
        return reload()

    with monkeypatch.context() as patch:
        patch.setattr(s.imp._State, "writing", writing_state)
        patch.setattr(harness.store._chain, "reload", corrupt)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert (got.status, got.reason) == ("blocked", "unknown")
    assert got.detail["code"] == "G6_E_WORKFLOW_RECORD_UNREADABLE"
    assert not locked
    with s.imp._State().writing() as ledger:
        assert not s.imp._of(s.imp._bodies(ledger.entries()), "approval")
    assert not T.typed(s, "candidate_approval")


@pytest.mark.parametrize("mutation", ["activation", "rollback"])
def test_completed_head_move_after_reload_requires_fresh_read(session, monkeypatch, mutation):
    import subprocess
    import sys

    from g6.metaharness import adapt
    from tests.harness.test_improvement_fu import two_stage_workflow

    s = session
    made = two_stage_workflow(s.imp)
    harness = adapt(made["workflow"], made["factory"], clock=T.rig.Clock())
    assert harness.confirm("Ada")["code"] == "G6_E_META_CONFIRMED"
    _, first = T.drafted(s, harness, "first")
    old = first.detail["decision_digest"]
    assert T.person_approves(s.imp, made, old)["code"] == "G6_E_META_ACTIVATED"
    _, second = T.drafted(s, harness, "second", delta={"extra_checks": ["edge", "other"]})
    new = second.detail["decision_digest"]
    if mutation == "rollback":
        assert T.person_approves(s.imp, made, new)["code"] == "G6_E_META_ACTIVATED"
    decision = new if mutation == "rollback" else old
    writing, ours = s.imp._State.writing, harness._ours
    locked, moved = [], []

    @contextmanager
    def writing_state(state):
        with writing(state) as ledger:
            locked.append(True)
            try:
                yield ledger
            finally:
                locked.pop()

    def observe():
        if locked and not moved:
            worker = ("from tests.harness.test_improvement_fu import move_in_process; "
                      "import sys; move_in_process(*sys.argv[1:])")
            child = subprocess.run([sys.executable, "-B", "-c", worker, str(s.tmp), mutation, new],
                                   capture_output=True, text=True, timeout=30)
            assert child.returncode == 0, child.stdout + child.stderr
            moved.append(True)
        return ours()

    with monkeypatch.context() as patch:
        patch.setattr(s.imp._State, "writing", writing_state)
        patch.setattr(harness, "_ours", observe)
        got = s.imp.approve(decision, frame=s.frame, harness=harness)
    assert moved and not locked
    assert got.status == "invalid"
    assert not s.imp._of(s.imp._State().rows(), "approval", result="approved")
