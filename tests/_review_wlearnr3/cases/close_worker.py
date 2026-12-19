"""Crash after the durable intent; no learning or replay has started."""
import os
import sys
from g6.workforce import api, coding_learning as cl

wf = api.bind(db_dir=sys.argv[1])
mid = sys.argv[2]
if hasattr(cl, "_close_claim"):
    assert cl._close_claim(wf, mid)
else:
    cl.learn = lambda *args: os._exit(73)
    cl.at_close(wf, mid)
os._exit(73)
