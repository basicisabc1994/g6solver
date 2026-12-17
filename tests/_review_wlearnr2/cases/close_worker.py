"""Real process / SQLite close, deterministic kill points; only replay execution is stood in for."""
from pathlib import Path
import json
import os
import sys
import time
from g6.workforce import api, coding_learning as cl
from learning_helpers import PATCH

db, mid, mode, control = sys.argv[1:]
control = Path(control)
wf = api.bind(db_dir=db)
type(wf.ledger).last_artifact = lambda self, *args: {
    "content": {"files": {"policy.py": PATCH}}, "artifact_id": "fixture-patch", "run_id": "fixture-run"}


def mark(kind):
    with (control / (kind + ".log")).open("a", encoding="utf-8") as output:
        output.write(str(os.getpid()) + "\n")
        output.flush()
        os.fsync(output.fileno())


real_learn = cl.learn
def learn(*args):
    mark("learn")
    if mode == "before_learn":
        os._exit(73)
    if mode == "hold":
        (control / "entered").write_text("ready")
        end = time.monotonic() + 20
        while not (control / "release").exists():
            if time.monotonic() > end:
                raise RuntimeError("review release timed out")
            time.sleep(0.02)
    return real_learn(*args)
cl.learn = learn


def replay(*args):
    mark("replay")
    if mode == "after_replay":
        os._exit(73)
    return {"executed": True, "value": True, "execution_id": "fixture-" + str(os.getpid())}
cl._replay = replay

real_record = type(wf.missions).record_event
def record(self, *args, **kwargs):
    if cl.CLOSE_REF in kwargs.get("detail", {}).get("refs", {}) and mode == "before_row":
        mark("before_row")
        os._exit(73)
    return real_record(self, *args, **kwargs)
type(wf.missions).record_event = record
result = cl.at_close(wf, mid)
print(json.dumps(result))
