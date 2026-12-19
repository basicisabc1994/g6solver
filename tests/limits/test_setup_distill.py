# SPDX-License-Identifier: Apache-2.0
"""Must-close limits for setup and distillation (0.5.0): review-ent2#6, review-dfufu3r4#2 and #4.

ent2#6: accepting G6's ``AGENTS.md`` rewrite keeps the file's owner, group, access list and hidden attribute on
Windows, or leaves the file as it was and says why. The access-list fixtures are this test's own files in its own
temporary folder, removed at the end.
dfufu3r4#2: a restore whose activation committed and whose later step failed answers with its decision.
dfufu3r4#4: a distillation job that recorded a row and then failed names the row, never "before any state change".
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import stat
import subprocess
import time
from ctypes import wintypes

import pytest

from g6.cli import setup
from g6.distill import ledger, records as r
from g6.mcp import distill, distill_backend
from g6.mcp.instructions import agents_block

WINDOWS = os.name == 'nt'
INFO = 0x1 | 0x2 | 0x4
RESTRICTIVE = 'D:P(A;;FA;;;OW)(A;;FR;;;SY)'


# --- review-ent2#6 -----------------------------------------------------------------------------------------------

def _apis():
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    advapi.GetNamedSecurityInfoW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.DWORD] + [
        ctypes.POINTER(ctypes.c_void_p)] * 5
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR), ctypes.c_void_p]
    advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    advapi.SetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.SetFileAttributesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
    return advapi, kernel


def _rules(path):
    advapi, kernel = _apis()
    sd, text = ctypes.c_void_p(), wintypes.LPWSTR()
    null = ctypes.POINTER(ctypes.c_void_p)()
    assert advapi.GetNamedSecurityInfoW(str(path), 1, INFO, null, null, null, null, ctypes.byref(sd)) == 0
    try:
        assert advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, INFO, ctypes.byref(text), None)
        return text.value
    finally:
        kernel.LocalFree(text)
        kernel.LocalFree(sd)


def _restrict_and_hide(path):
    advapi, kernel = _apis()
    sd = ctypes.c_void_p()
    assert advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(RESTRICTIVE, 1, ctypes.byref(sd), None)
    try:
        assert advapi.SetFileSecurityW(str(path), 0x4 | 0x80000000, sd)
    finally:
        kernel.LocalFree(sd)
    assert kernel.SetFileAttributesW(str(path), stat.FILE_ATTRIBUTE_HIDDEN)


@pytest.fixture
def agents(tmp_path, monkeypatch):
    home = tmp_path / 'codex'
    home.mkdir()
    monkeypatch.setenv('CODEX_HOME', str(home))
    target = home / 'AGENTS.md'
    target.write_bytes(b'# My rules\n\n- Keep diffs small.\n')
    yield target
    if WINDOWS:
        _apis()[1].SetFileAttributesW(str(target), stat.FILE_ATTRIBUTE_NORMAL)
    target.unlink(missing_ok=True)


def _setup_codex(monkeypatch, answer):
    """``g6 setup --client codex`` as the person runs it: registration through the client's CLI (faked), then the
    ``AGENTS.md`` offer answered ``answer``."""
    import g6.cli
    parser = argparse.ArgumentParser()
    setup.add_arguments(parser)
    args = parser.parse_args(['--client', 'codex'])
    monkeypatch.setattr('g6.core.outside.find_program', lambda client: 'fixture-' + client)
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess(a, 0, '', ''))
    monkeypatch.setattr(g6.cli, 'main', lambda *a: 0)
    monkeypatch.setattr(setup, 'codex_hooks', lambda *a, **k: False)
    asked, said = [], []
    setup.register_clients(args, ['codex'], said.append, lambda prompt: asked.append(prompt) or answer)
    return asked, '\n'.join(said)


@pytest.mark.skipif(not WINDOWS, reason='Windows access lists and attributes')
@pytest.mark.parametrize('kind', ['restricted_and_hidden', 'control_inherited'])
def test_setup_rewrite_keeps_the_access_list_and_hidden_attribute(agents, monkeypatch, kind):
    if kind == 'restricted_and_hidden':
        _restrict_and_hide(agents)
    before, hidden = _rules(agents), os.stat(agents).st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN
    asked, said = _setup_codex(monkeypatch, 'y')
    assert any('keeps its permission bits and, on Windows, its access rules and hidden attribute' in a for a in asked)
    assert agents_block().encode() in agents.read_bytes(), said
    assert _rules(agents) == before
    assert os.stat(agents).st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN == hidden
    assert not [p for p in agents.parent.iterdir() if p.name.startswith('.g6-agents-')]


def test_rules_that_cannot_be_given_leave_the_file_as_it_was(agents, monkeypatch):
    original = agents.read_bytes()

    def refused(source, destination):
        raise PermissionError('fixture')

    monkeypatch.setattr(setup, '_keep_windows_rules', refused)
    asked, said = _setup_codex(monkeypatch, 'y')
    assert asked and agents.read_bytes() == original
    assert 'its access rules or hidden attribute could not be given to the new file (PermissionError)' in said
    assert agents_block() in said                                        # the block to add by hand
    assert not [p for p in agents.parent.iterdir() if p.name.startswith('.g6-agents-')]


def test_control_declining_writes_nothing(agents, monkeypatch):
    original = agents.read_bytes()
    asked, said = _setup_codex(monkeypatch, 'n')
    assert asked and agents.read_bytes() == original and 'Nothing was written' in said


# --- review-dfufu3r4#2 -------------------------------------------------------------------------------------------

def _committed(publication, decision):
    error = ledger.CommittedStepsRefusal()
    error.publication_committed = publication
    error.decision = decision
    error.committed_steps = [('reservation', 'a' * 64), ('activation', 'b' * 64)] if publication else []
    return error


def test_a_restore_that_activated_answers_with_its_decision(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    decision = {'verdict': 'admit_probation', 'entry_id': 'c' * 64}

    def restore():
        raise _committed(True, decision)

    result, cleanup = distill._owner_decision(restore, short_transaction=False)
    assert result == decision
    assert cleanup['publication_committed'] is True and 'cleanup_pending' not in cleanup
    assert [step['kind'] for step in cleanup['committed_steps']] == ['reservation', 'activation']


def test_control_a_request_that_published_nothing_stays_a_refusal(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))

    def restore():
        raise _committed(False, None)

    with pytest.raises(ledger.CommittedStepsRefusal):
        distill._owner_decision(restore, short_transaction=False)


def test_a_backend_code_refusal_never_claims_no_state_change(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))

    class Backend(Exception):
        code = 'G6_E_DISTILL_STALE'

    reply = distill._refusal(Backend())
    assert reply['ok'] is False and 'before any state change' not in reply['rollback_or_containment']


# --- review-dfufu3r4#4 -------------------------------------------------------------------------------------------

def test_named_steps_turn_a_plain_failure_into_the_committed_steps_refusal(tmp_path, monkeypatch):
    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    plain = OSError('refused')
    assert distill_backend._named_steps(plain, []) is plain                        # control: nothing recorded
    named = distill_backend._named_steps(plain, [('concept', 'd' * 64)])
    assert isinstance(named, ledger.CommittedStepsRefusal)
    reply = named.g6_refusal()
    assert reply['committed_steps'] == [{'kind': 'concept', 'id': 'd' * 64}]
    assert 'before any state change' not in reply['rollback_or_containment'].lower()
    assert 'concept ' + 'd' * 64 in reply['rollback_or_containment']
    partial = ledger.PartialAuthorityWrite(())
    partial.committed_steps = [('activation', 'e' * 64)]
    assert distill_backend._named_steps(partial, [('concept', 'd' * 64)]) is partial
    assert partial.committed_steps == [('concept', 'd' * 64), ('activation', 'e' * 64)]


@pytest.mark.parametrize('fail_at', ['contract', 'concept'], ids=['after_the_concept', 'control_at_the_concept'])
def test_a_distill_job_names_the_concept_it_recorded(tmp_path, monkeypatch, fail_at):
    from g6.core.ledger import digest
    from g6.core.llm import FakeLLM
    from g6.distill.ledger import Stores
    from g6.distill.synthesis import Synthesizer
    from g6.mcp.distill_backend import Service
    from g6.metaharness.jobs import Jobs
    from tests.distill.test_records import bodies

    monkeypatch.setenv('G6_HOME', str(tmp_path / 'home'))
    (tmp_path / 'home' / 'distill').mkdir(parents=True)
    monkeypatch.setattr('g6.core.door.allowed_sensitive', lambda: {'metaharness.distill_start'})
    before = {'tests/test_train.py': 'def test_training():\n    assert answer(2) == 3\n'}
    after = {'tests/test_train.py': 'def test_training():\n    pass\n'}
    failure = r.FailureRecord(**(bodies()[0][1] | {'case_ref': digest((before, after)),
        'provenance': {'scope': 'g6_public_archive', 'case': {'before': before, 'after': after}}}))
    Stores().for_model(r.FailureRecord).put(failure)
    fake = FakeLLM(default=json.dumps({key: bodies()[1][1][key] for key in
        ('statement', 'observable_features', 'falsifier', 'prediction', 'worth')}))
    real = distill_backend._put_once

    def put_once(record):
        if isinstance(record, r.MethodContract if fail_at == 'contract' else r.Concept):
            raise OSError('the write was refused and rolled back')
        return real(record)

    monkeypatch.setattr(distill_backend, '_put_once', put_once)
    jobs, door = Jobs(), {}

    class Server:
        def tool(self):
            return lambda fn: door.setdefault(fn.__name__, fn)

    distill.register(Server(), object, jobs, backend=Service(jobs=jobs, synthesizer=Synthesizer(caller=fake)))
    try:
        started = door['g6_distill_start']('test_weakening', failure.record_id)
        assert started.get('job_id'), started
        deadline = time.monotonic() + 120
        while (reply := door['g6_distill_job'](started['job_id'], 'full')).get('status') in {'pending', 'running'}:
            assert time.monotonic() < deadline, 'the job did not finish'
            time.sleep(.02)
    finally:
        jobs.close()
    concepts = Stores().for_model(r.Concept).list()
    words = str(reply.get('rollback_or_containment', ''))
    assert reply['status'] == 'failed'
    if fail_at == 'concept':
        assert not concepts and reply.get('warning_card', {}).get('code') == 'G6_E_JOB_FAILED'
        return
    [concept] = concepts
    assert 'before any state change' not in words.lower(), words
    assert reply['committed_steps'] == [{'kind': 'concept', 'id': concept.concept_id}]
    assert reply.get('warning_card', {}).get('code') == 'G6_E_DISTILL_INPUT'
