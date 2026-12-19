"""Review 4 of fu-3: a restore whose activation committed is answered ``ok`` False, blocked-escalated,
G6_E_DISTILL_INPUT, with no decision, when a later read of that request fails and nothing needs undoing.

Repairs 1 and 2 answer a restore whose activation committed with its decision, whatever happens afterwards
(``mcp.distill._owner_decision``: "Capture the result before the short owner transaction's cleanup can fail": the
handler takes ``error.decision`` and adds ``publication_committed``/``cleanup_pending``). It does so in
``except PartialAuthorityWrite``. Repair 3 makes ``acceptance_gate._publication_context`` turn every OTHER error of a
request that recorded steps into the new ``CommittedStepsRefusal`` (an ``OSError``, not a ``PartialAuthorityWrite``).
The context still sets ``error.publication_committed = True`` and ``error.decision`` (the captured activation) on it,
but ``_owner_decision`` no longer sees the error: it reaches ``_envelope`` and is rendered by ``refusal`` as a blocked
reply. The person who restored a method reads ``ok`` False, ``completion_state`` blocked-escalated, the input-refusal
code G6_E_DISTILL_INPUT and no verdict, while the library holds the method at probation/A1 by this very request.

After the activation a single-method restore only reads (the receipt of the admission is already in the journal), so
the condition is a read: real disk, nothing is refused by the test. Another program opens ``library.jsonl`` and shares
nothing (``CreateFileW`` with share mode 0: an editor saving, a backup taking the file) right after the activation
transaction ended, and keeps it until the reply is read. The controls are another program opening
``authority_intent.json`` for reading right after the activation's commit mark instead (repair 2's case: the removal
of the committed intent is refused and the reply is the decision with ``cleanup_pending``), and no other program.
"""
import asyncio
import ctypes
from ctypes import wintypes
import os

import pytest

from g6.core.storage import state_path
from g6.distill import acceptance_gate as gate, ledger, records as r
from g6.distill.ledger import Stores
from g6.distill.library import Library
from g6.mcp import consent, distill
from g6.mcp.distill_backend import Service
from tests.distill import test_acceptance_gate as acceptance
from tests.distill.test_records import bodies

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows sharing modes')


def tools(monkeypatch, registration):
    found = {}

    class Server:
        def tool(self):
            return lambda fn: found.setdefault(fn.__name__, fn)

    async def accept(*args):
        return 'accept', {'confirm': 'change', 'name': 'Owner'}, ''

    monkeypatch.setattr(consent, 'elicit', accept)
    distill.register(Server(), object, None, backend=Service(registration=registration))
    return found


def open_sharing_nothing(path):
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)   # GENERIC_READ, no sharing
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    return lambda: kernel32.CloseHandle(handle)


def another_program(monkeypatch, which):
    """``library``: takes ``library.jsonl`` unshared once the activation transaction has ended. ``intent``: opens
    ``authority_intent.json`` for reading right after the commit mark of the activation (its 13th publication)."""
    held, count = [], [0]
    activated, publish = gate._published_activation, ledger._replace_intent

    def after_activation(answer):
        activated(answer)
        if which == 'library' and not held:
            held.append(open_sharing_nothing(state_path('distill', 'library.jsonl')))

    def published(content):
        publish(content)
        count[0] += 1
        if which == 'intent' and count[0] == 13:
            held.append(open(ledger._intent_path(), 'rb').close)

    monkeypatch.setattr(gate, '_published_activation', after_activation)
    monkeypatch.setattr(ledger, '_replace_intent', published)
    return held


@pytest.mark.parametrize('which', ['library', 'intent', ''], ids=[
    'library_taken_unshared_after_the_activation', 'control_intent_held_after_the_commit_mark', 'control_works'])
def test_a_restore_that_activated_the_method_answers_with_its_decision(monkeypatch, tmp_path, which):
    _, candidate, _, frozen, _ = acceptance.rig.__wrapped__(monkeypatch, tmp_path)
    withdrawn = r.LibraryEntry(**(bodies()[4][1] | {
        'candidate_id': candidate.candidate_id, 'status': 'withdrawn', 'authority': 'A0',
        'regression_suite': [{'case_ref': frozen.acceptance[0].case.case_id, 'verdict': 'concern'}]}))
    Stores().for_model(r.LibraryEntry).put(withdrawn)
    decide = tools(monkeypatch, frozen.registration_sha256)['g6_library_decide']
    held = another_program(monkeypatch, which)
    try:
        reply = asyncio.run(decide(withdrawn.entry_id, 'restore', 'the person restores it', object()))
    finally:
        for close in held:
            close()
    assert len(held) == (1 if which else 0)
    [current] = Library().list()
    assert (current.status, current.authority) == ('probation', 'A1')      # this request restored the method
    assert not ledger._intent_path().exists()
    said = (reply.get('ok'), reply.get('completion_state'), reply.get('warning_card', {}).get('code'),
            reply.get('verdict'), reply.get('entry_id'))
    assert reply.get('verdict') == 'admit_probation' and reply.get('entry_id') == current.entry_id, (
        f'the library holds the method at {(current.status, current.authority)} as entry {current.entry_id[:12]}, '
        f'restored by this request; the person is answered ok={said[0]!r}, {said[1]}, {said[2]}, verdict={said[3]!r}: '
        f"{str(reply.get('error'))[:60]!r} ... {str(reply.get('rollback_or_containment'))[-60:]!r}")
    assert reply.get('ok') is not False
    if which == 'intent':
        assert reply.get('publication_committed') is True and reply.get('cleanup_pending') is True
