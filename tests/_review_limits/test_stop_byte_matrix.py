"""Interrupt each byte of both stop files and compare receipts to reopened bytes."""
from pathlib import Path
from types import SimpleNamespace

from g6.mcp import improve
from g6.self_maintenance import envelope


def test_each_byte_cut_of_both_stop_entries_is_reported_exactly(tmp_path, monkeypatch):
    reason, ident = "stop \N{ROCKET} now", "review-byte-cut"
    entries = dict(zip((envelope.STOP_FILE, envelope.STOPS_FILE), envelope.stop_entries(reason, ident)))
    parts = {envelope.STOP_FILE: "its line in the STOP file", envelope.STOPS_FILE: "its count in stops.log"}
    real_open = open
    monkeypatch.setattr(improve, "uuid4", lambda: SimpleNamespace(hex=ident))

    for filename, entry in entries.items():
        for old in (False, True):
            for cut in range(len(entry.encode("utf-8")) + 1):
                root = tmp_path / f"{filename}-{old}-{cut}"
                root.mkdir()
                (root / "settings.json").write_text("{}", encoding="utf-8")
                if old:
                    (root / filename).write_bytes(b"old reason\nold-id\n")

                class Interrupted:
                    def __enter__(self):
                        self.handle = real_open(root / filename, "ab")
                        return self

                    def write(self, text):
                        self.handle.write(text.encode("utf-8")[:cut])
                        self.handle.flush()
                        raise OSError("interrupted at selected byte")

                    def __exit__(self, *args):
                        self.handle.close()

                def opened(path, mode="r", *args, **kwargs):
                    if Path(path) == root / filename and mode == "a":
                        return Interrupted()
                    return real_open(path, mode, *args, **kwargs)

                with monkeypatch.context() as patch:
                    patch.setattr(envelope, "open", opened, raising=False)
                    reply = improve.stop(str(root), reason)
                assert reply["recorded"][parts[filename]] is (cut == len(entry.encode("utf-8"))), (filename, old, cut, reply)
                for name, text in entries.items():
                    assert reply["recorded"][parts[name]] == (text.encode("utf-8") in (root / name).read_bytes())
