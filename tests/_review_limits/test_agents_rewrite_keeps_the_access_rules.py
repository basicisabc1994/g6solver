"""Limit review-ent2#6 (reproduction written from KNOWN_LIMITS.md; no original review test exists): accepting G6's
``AGENTS.md`` rewrite (``g6 setup --client codex``, ``setup.codex_agents``) loses the file's hidden attribute and its
access control list, because the new file replaces the old one and takes its folder's inherited rules.

The test owns its fixture: it creates its own ``AGENTS.md`` in its own temporary folder, gives that one file a
protected access list (full control for the file's owner, read for SYSTEM) and the hidden attribute, and removes it at
the end. The control is an ordinary file with the folder's inherited rules.
"""
import ctypes
from ctypes import wintypes
import os
import stat

import pytest

from g6.cli import setup
from g6.mcp.instructions import agents_block

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='Windows access control lists and attributes')

INFO = 0x1 | 0x2 | 0x4                    # owner, group, discretionary access list
RESTRICTIVE = 'D:P(A;;FA;;;OW)(A;;FR;;;SY)'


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


def rules(path):
    advapi, kernel = _apis()
    sd = ctypes.c_void_p()
    null = ctypes.POINTER(ctypes.c_void_p)()
    error = advapi.GetNamedSecurityInfoW(str(path), 1, INFO, null, null, null, null, ctypes.byref(sd))
    assert error == 0, error
    text = wintypes.LPWSTR()
    try:
        assert advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, 1, INFO, ctypes.byref(text), None)
        return text.value
    finally:
        kernel.LocalFree(text)
        kernel.LocalFree(sd)


def restrict(path):
    advapi, kernel = _apis()
    sd = ctypes.c_void_p()
    assert advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW(RESTRICTIVE, 1, ctypes.byref(sd), None)
    try:
        assert advapi.SetFileSecurityW(str(path), 0x4 | 0x80000000, sd), ctypes.get_last_error()
    finally:
        kernel.LocalFree(sd)


def hide(path):
    _, kernel = _apis()
    assert kernel.SetFileAttributesW(str(path), stat.FILE_ATTRIBUTE_HIDDEN)


@pytest.mark.parametrize('kind', ['restricted_and_hidden', 'control_inherited'])
def test_accepting_the_rewrite_keeps_the_files_access_rules_and_hidden_attribute(tmp_path, monkeypatch, kind):
    home = tmp_path / 'codex'
    home.mkdir()
    monkeypatch.setenv('CODEX_HOME', str(home))
    target = home / 'AGENTS.md'
    target.write_bytes(b'# My rules\n\n- Keep diffs small.\n')
    try:
        if kind == 'restricted_and_hidden':
            restrict(target)
            hide(target)
        before = rules(target)
        hidden = os.stat(target).st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN
        said = []
        setup.codex_agents(lambda prompt: 'y', said.append)
        assert agents_block().encode() in target.read_bytes(), said[-1]
        after = rules(target)
        assert after == before, f'the person accepted the rewrite; access rules were {before!r}, now {after!r}'
        assert os.stat(target).st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN == hidden
    finally:
        _apis()[1].SetFileAttributesW(str(target), stat.FILE_ATTRIBUTE_NORMAL)
        target.unlink(missing_ok=True)
