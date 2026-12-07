"""Review 4, finding LC4-7: one failed read of receipts.jsonl makes the next receipt write drop every other receipt.

`_receipt_lines` (lifecycle.py:83-89) returns `([], True)` when the file cannot be read (`OSError`), and its writers
treat that as "no lines": `_receipt` writes `[*kept, row]` with `kept == []`, and expiry's retention step writes `[]`.
The policy: "A line G6 cannot read as a receipt ... is dropped the next time G6 writes the file; the other lines are
kept." and "A completed line is never rewritten or merged into by a later deletion".

Observed on Windows: a program holding the file without read sharing (CreateFileW, share write|delete) makes the read
fail, but `os.replace` onto it then fails too, so nothing is written and no receipt is lost (the Windows control below).
The portable test makes only the read fail, as any transient OSError between the read and the write would (EIO,
EMFILE, a sharing violation that ends in between).
"""
import hashlib
import os
import pathlib

import pytest

from g6.harness.workflow import lifecycle, policy
from g6.harness.workflow.record import ProjectRecord


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


PROJECT = sha("lc4 receipts read project")
TASKS = [sha(f"lc4 receipts read task {n}") for n in range(3)]


def two_completed_deletions():
    record = ProjectRecord(PROJECT)
    for n, task in enumerate(TASKS):
        record.start_run(task, "loop_session", f"origin-{n}", baseline_sha256=sha("b"))
    for task in TASKS[:2]:
        assert lifecycle.delete(PROJECT, scope="task", ident=task, by="person")["status"] == "deleted"
    earlier = lifecycle.receipts(PROJECT)
    assert [r["reason"] for r in earlier] == ["deletion_requested"] * 2
    return record, earlier


def test_lc4_7_a_failed_read_of_the_receipts_does_not_drop_the_earlier_receipts(home, monkeypatch):
    record, earlier = two_completed_deletions()
    path = record.root / policy.RECEIPTS
    real = pathlib.Path.read_bytes
    failed = []

    def read_bytes(self):
        if self == path and not failed:
            failed.append(True)
            raise PermissionError("in use by another program")
        return real(self)
    monkeypatch.setattr(pathlib.Path, "read_bytes", read_bytes)
    reply = lifecycle.delete(PROJECT, scope="task", ident=TASKS[2], by="person")
    monkeypatch.setattr(pathlib.Path, "read_bytes", real)
    rows = lifecycle.receipts(PROJECT)
    assert failed and reply["status"] in ("deleted", "incomplete")
    assert all(row in rows for row in earlier), f"earlier receipts lost; now held: {len(rows)} line(s)"


@pytest.mark.skipif(os.name != "nt", reason="Windows share-mode semantics")
def test_lc4_7_control_windows_a_reader_without_read_sharing_also_blocks_the_replace(home):
    import ctypes
    from ctypes import wintypes

    record, earlier = two_completed_deletions()
    path = record.root / policy.RECEIPTS
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    GENERIC_READ, FILE_SHARE_WRITE, FILE_SHARE_DELETE, OPEN_EXISTING = 0x80000000, 2, 4, 3
    handle = kernel.CreateFileW(str(path), GENERIC_READ, FILE_SHARE_WRITE | FILE_SHARE_DELETE, None,
                                OPEN_EXISTING, 0, None)
    assert handle not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
    try:
        with pytest.raises(PermissionError):
            path.read_bytes()                       # the file is held without read sharing
        reply = lifecycle.delete(PROJECT, scope="task", ident=TASKS[2], by="person")
    finally:
        kernel.CloseHandle(handle)
    rows = lifecycle.receipts(PROJECT)
    assert (reply["status"], reply["removed"]) == ("incomplete", 0), reply      # the first receipt write failed
    assert rows == earlier


def test_lc4_7_control_with_a_readable_file_every_receipt_is_kept(home):
    record, earlier = two_completed_deletions()
    assert lifecycle.delete(PROJECT, scope="task", ident=TASKS[2], by="person")["status"] == "deleted"
    rows = lifecycle.receipts(PROJECT)
    assert rows[:2] == earlier and len(rows) == 3
