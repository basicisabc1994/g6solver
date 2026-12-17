"""Default reply differential against the named base; inventory negative controls."""
import ast
import copy
import inspect
import json
from pathlib import Path
import subprocess

import pytest

from g6.mcp import review_reply
from tests.repair_question6.test_reply_inventory import assert_inventory


@pytest.fixture(scope="module")
def base_compact():
    source = subprocess.check_output(
        ["git", "show", "dce5aecd:src/g6/mcp/review_reply.py"], text=True, encoding="utf-8")
    tree = ast.parse(source)
    compact = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "compact")
    namespace = dict(vars(review_reply))
    exec(compile(ast.Module(body=[compact], type_ignores=[]), "dce5aecd:review_reply.compact", "exec"), namespace)
    return namespace["compact"]


@pytest.mark.parametrize("mounted", [False, True], ids=["unmounted", "mounted"])
@pytest.mark.parametrize("count", [0, 1, 20])
def test_compact_preserves_every_other_default_field(base_compact, mounted, count):
    assessment = dict(report="Report \u20ac\n" * 3, outcome="insufficient_evidence",
                      card={"text": "Card"},
                      reasons=[dict(stage="integrity" if i == 0 else "evidence", code="code", detail="x" * 1400)
                               for i in range(count)],
                      next_actions=["action" * 300] * count, unknowns=["unknown" * 200] * count,
                      completion=dict(probe_notes=dict(count=3, held_for_person=True), follow_up=[]))
    plain = dict(assessment=assessment, merge=dict(status="requires_separate_approval"), ok=True,
                 request_id="request", evidence=[dict(source="fixture", summary="summary" * 300)] * count)
    reply = copy.deepcopy(plain)
    if mounted:
        reply["assessment"]["mode_route"] = dict(router="cold_rule", mode="fast", reason="off")
    actual = review_reply.compact(reply, "review3-job", None)
    expected = base_compact(plain, "review3-job", None)
    if mounted:
        assert actual["assessment"].pop("mode_route") == reply["assessment"]["mode_route"]
    assert json.dumps(actual, ensure_ascii=False) == json.dumps(expected, ensure_ascii=False)


def test_compact_pin_and_unnamed_ifexp_control():
    inventory = json.loads(Path("tests/repair_question6/reply_paths.json").read_text(encoding="utf-8"))
    expected = inventory["src/g6/mcp/review_reply.py"]
    source = inspect.getsource(review_reply)
    assert_inventory(source, expected)
    tree = ast.parse(source)
    compact = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "compact")
    compact.body.insert(1, ast.parse("unnamed = True if planted else False").body[0])
    with pytest.raises(AssertionError, match="missing from named inventory"):
        assert_inventory(ast.unparse(tree), expected)
