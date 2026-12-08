"""Small offline Lean experiments; paths never saved in diagnostic files."""
from pathlib import Path
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from g6.lean.lean_output import parse_messages

program = os.environ.get("G6_LEAN", str(Path.home() / ".elan/toolchains/leanprover--lean4---v4.32.0/bin/lean.exe"))
folder = HERE / "experiments"
folder.mkdir(exist_ok=True)
source = """set_option pp.fullNames true
namespace Change
private def zero : Nat := 0
theorem native_zero : zero = zero := by native_decide
end Change
namespace Change
private def zero : Nat := 1
end Change
#print Change.native_zero._native.native_decide.ax_1_1
"""
(folder / "Certificate.lean").write_bytes(source.encode("utf-8"))
result = subprocess.run([program, "--json", "Certificate.lean"], cwd=folder, capture_output=True, encoding="utf-8", timeout=60)
messages, other = parse_messages(result.stdout)
safe = [{k: m[k] for k in ("severity", "line", "text")} for m in messages]
(folder / "diagnostics.json").write_text(json.dumps(safe, ensure_ascii=True), encoding="utf-8")
print(json.dumps({"exit": result.returncode, "messages": safe, "other": bool(other)}, ensure_ascii=True))
