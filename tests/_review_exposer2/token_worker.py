"""Python-only subprocess for a cross-process token race; no host programs or network."""
import json
from pathlib import Path
import socket
import sys
import time


def forbidden(*args, **kwargs):
    raise AssertionError("Review worker forbids network")


socket.socket.connect = forbidden
socket.socket.connect_ex = forbidden
from g6.action_gating import native_ops, token_ops
from g6.action_gating.token_store import ActionGatingStore

db, data, folder, index = sys.argv[1:]
folder = Path(folder)
native_ops._STORE = ActionGatingStore(db)  # connection exists before either consumer is released
load = native_ops._STORE.load_gate_authorization


def simultaneous_load(value):
    record = load(value)
    (folder / ("loaded_" + index)).write_text("loaded", encoding="utf-8")
    deadline = time.monotonic() + 20
    while not all((folder / f"loaded_{i}").exists() for i in range(2)):
        if time.monotonic() > deadline:
            raise TimeoutError("other consumer did not load")
        time.sleep(0.01)
    return record


native_ops._STORE.load_gate_authorization = simultaneous_load
(folder / ("ready_" + index)).write_text("ready", encoding="utf-8")
deadline = time.monotonic() + 20
while not (folder / "go").exists():
    if time.monotonic() > deadline:
        raise TimeoutError("parent did not release race")
    time.sleep(0.01)
reply = token_ops.token_infer("action_gating", "consume_gate_token", token_ops.GateTokenInput(**json.loads(data)))
print(json.dumps(reply.unwrap()))
