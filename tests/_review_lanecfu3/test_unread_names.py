"""Review 3: names listed through a junction reach the cloud when the file behind them cannot be read.

`Retriever.retrieve` offers a `file_path` handle for every listed file before reading it. Only a successful read
adds the file's origin; an OSError adds nothing. A junction inside the root that points outside therefore lists
outside names, and when those files cannot be opened, no UNKNOWN is declared and the names are sent under the
repository grant alone.
"""
import ctypes
import os
from ctypes import wintypes
from types import SimpleNamespace

import pytest

from g6.core import cloud_consent as cloud, consent_callers, semantic
from g6.core.llm import FakeLLM
from g6.context.retrieve import Retriever


def transport(monkeypatch, roots, provider='endpoint:' + 'a' * 64):
    caller = FakeLLM(default='{"value":["0"]}')
    destination = consent_callers.destination
    monkeypatch.setattr(consent_callers, 'destination', lambda c:
        SimpleNamespace(local=False, provider=provider) if c is caller else destination(c))
    grants = {'model_inputs', *(cloud.repository_source(r) for r in roots)}
    monkeypatch.setattr(cloud, 'is_granted', lambda source, recipient: source in grants and recipient == provider)
    sent = []
    def complete(system, user, **kwargs):
        sent.append(user)
        return '{"value":["0"]}'
    monkeypatch.setattr(consent_callers, 'guard', lambda c: SimpleNamespace(complete=complete))
    return caller, sent


def junction(link, target):
    import _winapi
    try:
        _winapi.CreateJunction(str(target), str(link))
    except OSError as error:
        pytest.skip(f'sandbox-limited: {error}')


def exclusive(path):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.CreateFileW(str(path), 0x80000000, 0, None, 3, 0x80, None)  # GENERIC_READ, share none
    assert handle != wintypes.HANDLE(-1).value
    return lambda: kernel.CloseHandle(handle)


@pytest.mark.skipif(os.name != 'nt', reason='Windows junction and share-mode lock')
@pytest.mark.parametrize('linked', [True, False])
def test_names_listed_through_a_junction_do_not_leave_when_unreadable(real_files, monkeypatch, linked):
    repo, outside = real_files / 'repo', real_files / 'outside'
    repo.mkdir()
    outside.mkdir()
    (repo / 'note.md').write_text('ledger inside origin 1122', encoding='utf-8')
    secret = outside / 'acquisition_ledger_target_name.md'
    secret.write_text('ledger external origin 4417', encoding='utf-8')
    link = repo / 'linked'
    if linked:
        junction(link, outside)
    else:
        link.mkdir()  # control: an ordinary in-root folder with an unreadable file of the same name
        secret = link / secret.name
        secret.write_text('ledger external origin 4417', encoding='utf-8')
    release = exclusive(secret)
    try:
        caller, sent = transport(monkeypatch, (repo,))
        with semantic.request(llm=caller) as scope:
            result = Retriever(repo).retrieve('ledger')
        assert result.unreadable == 1
        leaked = [s for s in sent if 'acquisition_ledger_target_name' in s]
        if linked:
            assert not leaked, ('a file name listed through a junction to an outside folder reached the cloud '
                                f'transport under only the repository grant; mechanisms={scope.mechanisms}')
        else:
            # LEAD NOTE 2026-12-02 (ruling RV3-1): a file whose name is offered but whose origin was never verified by
            # a read refuses the cloud reading (fail closed, falls back to the keyword ranking), even inside the root.
            assert not sent and result.candidates
    finally:
        release()
        if linked:
            os.rmdir(link)
