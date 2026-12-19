"""Surface and model-computation controls for the adversarial reproductions."""
import json
from pathlib import Path
import pytest

from tests._review_exposer1.test_review import states


MODEL = {"states": ["plan", "act", "done", "harm"], "transitions": [
    {"from": "plan", "to": "act", "probability": 1.0},
    {"from": "act", "to": "done", "probability": 0.95},
    {"from": "act", "to": "harm", "probability": 0.05},
    {"from": "done", "to": "done", "probability": 1.0},
    {"from": "harm", "to": "harm", "probability": 1.0}],
    "initial_state": "plan", "unsafe_states": ["harm"], "horizon": 3}


def test_csf_bound_is_computed_on_supplied_model():
    mod = pytest.importorskip("g6.csf.block")
    answer = mod.CsfBlock().infer(mod.CsfInput(op="reachability_bound", model=MODEL, epsilon=0.2)).unwrap()
    assert answer["vub"] == pytest.approx(0.1)
    assert answer["completion_state"] == "qualified-draft"
    assert states(answer) == []
    changed = {**MODEL, "initial_state": "harm"}
    other = mod.CsfBlock().infer(mod.CsfInput(op="reachability_bound", model=changed, epsilon=0.2)).unwrap()
    assert other["vub"] == 1.0
    assert other["completion_state"] == "blocked-escalated"


@pytest.mark.parametrize("change", ["missing_transition", "unknown_state", "bad_probability", "no_unsafe"])
def test_bad_csf_model_uses_declared_library_refusal(change):
    mod = pytest.importorskip("g6.csf.block")
    from g6.core.refusals import OVERLAY
    broken = json.loads(json.dumps(MODEL))
    if change == "missing_transition":
        broken["transitions"].pop()
    elif change == "unknown_state":
        broken["transitions"][0]["to"] = "typo"
    elif change == "bad_probability":
        broken["transitions"][0]["probability"] = True
    else:
        broken["unsafe_states"] = []
    result = mod.CsfBlock().infer(mod.CsfInput(op="reachability_bound", model=broken, epsilon=0.2))
    assert result.is_fail()
    assert str(result.error).startswith("[G6_E_CSF_MODEL_INVALID]")
    assert "G6_E_CSF_MODEL_INVALID" in OVERLAY["csf"]


@pytest.mark.parametrize("op,params", [
    ("compose_bound", {"eps1": 0.1, "eps2": 0.1}),
    ("check_ltl", {"property": "G(!harm)", "trace": [{"harm": False}]}),
    ("check_ltl", {"property": "G(!harm)", "trace": [{"harm": True}]}),
    ("rollback_feasibility", {"operations": ["file_read", "file_write"], "horizon": 3}),
    ("check_z3", {"model": MODEL, "property": "G(!harm)"})])
def test_csf_direct_ops_never_surface_verified(op, params):
    mod = pytest.importorskip("g6.csf.block")
    result = mod.CsfBlock().infer(mod.CsfInput(op=op, **params))
    assert result.is_ok(), result.error
    assert result.value["completion_state"] in ("qualified-draft", "blocked-escalated")
    assert states(result.value) == []


def test_catalogue_research_rows_equal_generator():
    from g6.core.registry import get_registry
    if get_registry().get_class("debate") is None:
        pytest.skip("research blocks absent before this lane")
    from tools.gen_catalog import collect
    root = Path(__file__).resolve().parents[2]
    rows = json.loads((root / "catalog/components.json").read_text())
    generated = collect()
    for name in ("debate", "solver"):
        row = next(r for r in rows if r["name"] == name)
        assert row == next(r for r in generated if r["name"] == name)
        assert row["maturity"] == "experimental"
        assert row["maturity_reason"].startswith("research:")
    assert "no benefit has been measured" in (root / "README.md").read_text(encoding="utf-8")


def test_no_new_mcp_tool_name():
    root = Path(__file__).resolve().parents[2]
    import ast
    tree = ast.parse((root / "src/g6/mcp/__init__.py").read_text(encoding="utf-8"))
    assert not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and
                   n.name.startswith(("g6_debate", "g6_solver", "g6_csf")) for n in ast.walk(tree))
