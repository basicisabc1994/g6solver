import importlib.util
from pathlib import Path


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1] / "harness" / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


r1 = load("r3_repair1_helpers", "test_wire_learn_repair1.py")
h = load("r3_mcp_helpers", "test_wire_learn_2.py")
world = r1.world


def invoke(repo, source, **more):
    reply = h._invoke("algorithm_design", "autonomous_step", h._step(repo, source, **more))
    def no_verified(value):
        if isinstance(value, dict):
            assert value.get("verified") is not True, value
            assert value.get("completion_state") != "verified", value
            for child in value.values():
                no_verified(child)
        elif isinstance(value, list):
            for child in value:
                no_verified(child)
    no_verified(reply)
    return reply
