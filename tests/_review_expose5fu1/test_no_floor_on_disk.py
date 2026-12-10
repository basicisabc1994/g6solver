"""(b) No floor and no named_paths spelling ever reaches a file or a reply.

Ruling 10: floors are held in the process only. After saves, exports,
joined-spelling saves, loads, refused candidates, a hard-link export,
recoveries and a restart, every state, export and backup file must have the
3c44af7d shape (version, generation, library, domains, nothing else, written
exactly as json.dumps of that record), every lock file holds one NUL byte, and
no file or MCP reply carries a floor key (a canonical spelling path) or a floor
digest. Runs unchanged at 3c44af7d, where no floor exists.
"""
import json
import os
from pathlib import Path

import pytest

from support_x7 import (CORRUPT, NOT_TIGHTENED, REPLIES, allow_files, blocked, call, export,  # noqa: F401
                        floors, key, own_write, restart, setup, summary)

pytestmark = pytest.mark.timeout(120)

STATE_KEYS = {"version", "generation", "library", "domains"}
LIBRARY_KEYS = {"mu", "kappa", "k_permutations", "counter", "evals_per_domain", "entries"}


def variants(text):
    forms = {text, text.lower(), text.replace("\\", "/"), text.lower().replace("\\", "/")}
    return {form for value in forms for form in (value, json.dumps(value)[1:-1])}


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from strings(item)


def scan(root, secrets):
    """Check every file the server wrote under root; return the list checked."""
    checked = []
    for folder, _, names in os.walk(root):
        rel_folder = os.path.relpath(folder, root)
        if rel_folder.split(os.sep)[0] in {"g6", "codex", "claude"}:
            continue
        for name in names:
            path = Path(folder) / name
            data = path.read_bytes()
            checked.append(os.path.relpath(path, root))
            text = data.decode("utf-8", errors="replace")
            for secret in secrets:
                assert secret not in text, (os.path.relpath(path, root), "carries", secret[-40:])
            if name.endswith(".lock"):
                assert data == b"\0", (name, data[:40])
                continue
            assert name.endswith(".json"), ("unexpected file", os.path.relpath(path, root))
            state = json.loads(data)
            assert set(state) == STATE_KEYS, (os.path.relpath(path, root), sorted(state))
            assert set(state["library"]) == LIBRARY_KEYS, (os.path.relpath(path, root), sorted(state["library"]))
            assert state["version"] == 1 and type(state["generation"]) is int
            assert data == json.dumps(state).encode("utf-8"), os.path.relpath(path, root)
    return checked


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are required")
def test_no_floor_or_spelling_reaches_any_file_or_reply(monkeypatch, setup, tmp_path):
    import _winapi

    server, original, _ = setup
    act, bk, hl, alias = (tmp_path / name for name in ("act", "bk", "hl", "junction"))
    for folder in (act, bk, hl):
        folder.mkdir()
    allow_files(monkeypatch, server, tmp_path)
    active = act / "state.json"
    monkeypatch.setenv(server.STATE_ENV, str(active))
    seen = {}
    try:
        _winapi.CreateJunction(str(act), str(alias))
        server._library.save(str(active), server._domains)
        own_write(monkeypatch, server, 0.31)
        export(monkeypatch, server, "bk/backup.json")
        older = (bk / "backup.json").read_bytes()
        export(monkeypatch, server, "bk/backup.json")
        # Joined spelling: the export names the junction spelling of the active entry.
        export(monkeypatch, server, "junction/state.json")
        assert call(monkeypatch, server, "load_state", {"path": "junction/state.json"}).get("loaded")
        own_write(monkeypatch, server, 0.32)
        seen.update(floors(server))
        seen.update({k: (0, d) for k, d in server._library._saved_digests.items()})
        # Refused candidates: a rolled-back export target, by load and by export.
        newer = (bk / "backup.json").read_bytes()
        (bk / "backup.json").write_bytes(older)
        blocked(call(monkeypatch, server, "load_state", {"path": "bk/backup.json"}), NOT_TIGHTENED)
        blocked(call(monkeypatch, server, "save_state", {"path": "bk/backup.json"}), NOT_TIGHTENED)
        (bk / "backup.json").write_bytes(newer)
        # A refused fork of the active record, then the confirmed bytes come back.
        confirmed = active.read_bytes()
        forked = json.loads(confirmed)
        forked["library"]["mu"] = 0.6
        active.write_text(json.dumps(forked), encoding="utf-8")
        blocked(call(monkeypatch, server, "describe_domain", {"name": "toy"}), CORRUPT)
        blocked(call(monkeypatch, server, "record_evaluation", {
            "domain": "toy", "config_json": '{"x":0.7}', "objective": -0.2}), CORRUPT)
        active.write_bytes(confirmed)
        assert call(monkeypatch, server, "describe_domain", {"name": "toy"}).get("n_records") == 42
        # Recovery: the explicit backup load writes a strictly newer active record.
        assert call(monkeypatch, server, "load_state", {"path": "bk/backup.json"}).get("loaded")
        reply = call(monkeypatch, server, "revalidate", {"entry_id": original["entry_id"], "budget": 10})
        assert reply.get("completion_state") in {"qualified-draft", "blocked-escalated"}, summary(reply)
        # A hard link is a plain export target; the active file stays as it was.
        os.link(active, hl / "state.json")
        assert call(monkeypatch, server, "load_state", {"path": "hl/state.json"}).get("loaded")
        before = active.read_bytes()
        export(monkeypatch, server, "hl/state.json")
        assert active.read_bytes() == before
        seen.update(floors(server))
        seen.update({k: (0, d) for k, d in server._library._saved_digests.items()})
        secrets = set()
        for spelling, (_, digest) in seen.items():
            secrets |= variants(spelling)
            secrets.add(digest)
        secrets |= variants(str(tmp_path))
        restart(monkeypatch, server)
        assert call(monkeypatch, server, "describe_domain", {"name": "toy"}).get("n_records")
        checked = scan(tmp_path, secrets)
        assert {"act/state.json", "bk/backup.json", "hl/state.json"} <= {c.replace(os.sep, "/") for c in checked}
        decoded = {form.lower() for spelling in seen for form in
                   (spelling, spelling.replace("\\", "\\\\"), spelling.replace("\\", "/"))}
        decoded |= {digest for _, digest in seen.values()}
        for text in REPLIES:
            for value in strings(json.loads(text)):
                for secret in decoded:
                    assert secret not in value.lower(), ("reply carries", secret[-40:], value[:200])
    finally:
        if alias.is_junction():
            alias.rmdir()
