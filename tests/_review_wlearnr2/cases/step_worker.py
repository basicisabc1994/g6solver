"""Crash after a synthetic candidate actually executes; use the real durable controller."""
from pathlib import Path
import json
import os
import sys
from g6.algorithm_design import autonomous, step
from g6.algorithm_design.ir import DesignProblem
from g6.algorithm_design.resources import DeviceBudget
from g6.complexity.ir import FrozenIntent, Obligation, Requirement

home, repo, mode, log = sys.argv[1:]
os.environ["G6_HOME"] = home
base = "def double(x):\n    return x + x + 1\n"
candidate = "def double(x):\n    return x + x + 2\n"
mission = autonomous.DesignMission(
    repo=repo, files={"app/__init__.py": "", "app/logic.py": base}, package="app", source_root="",
    target_path="app/logic.py", tests=("tests/test_logic.py::test_double",),
    intent=FrozenIntent((Requirement("r1", "double(x) is 2x", "stated", "person"),),
                        (Obligation("o1", "r1", "double(2) == 4", "person", True),)),
    problem=DesignProblem(("sequence",), "membership"), environment_digest="env1",
    device=DeviceBudget(1_000_000, 100_000, 1_000_000), dimensions={"n": 50}, mode="swe", max_attempts=1)


class Runner:
    unconfined = ""

    def __init__(self, mission, **kwargs):
        pass

    def observation(self, source):
        return autonomous.TestObservation("failed", True, True, "fixture", "env", "checker", autonomous._sha(source),
                                          ("tests/test_logic.py::test_double",))

    def baseline(self, **kwargs):
        return self.observation(base)

    def run(self, source, **kwargs):
        ns = {}
        exec(compile(source, "review_fixture.py", "exec"), ns)
        assert ns["double"](2) == 6
        with Path(log).open("a") as handle:
            handle.write("executed\n")
            handle.flush()
            os.fsync(handle.fileno())
        if mode == "crash":
            os._exit(74)
        return self.observation(source)


step.RUNNER = Runner
result = step.run(mission, autonomous.PatchProposal(mission.target_path, candidate, "swe_refactor"))
print(json.dumps({"code": result.code, "body": result.body}))
