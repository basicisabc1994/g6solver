"""Time trusted, synthetic completion-certificate sources with the pinned local Lean.

Run from the repository root with PYTHONPATH=src. No receipts are minted and no
certificate is issued. Finds Lean only through g6.lean.runner.find_lean.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import time
from pathlib import Path

from g6.completion_certificate import LEAN_VERSION
from g6.lean.envelope import Refusal
from g6.lean.lean_output import parse_version_flag
from g6.lean.runner import find_lean

COUNTS = (10, 100, 1000)
NONCE = "0123456789abcdef0123456789abcdef"


def certificate_source(prelude: str, count: int) -> str:
    """Synthetic tested leaves, total status function, tier theorem and axiom lines."""
    if count not in COUNTS:
        raise ValueError("timing sizes are 10, 100 and 1000 obligations")
    lines = [prelude.rstrip(), "", "namespace Timing", "open G6.Cert", "inductive Obl where"]
    lines.extend(f"  | o{i}" for i in range(count))
    lines += ["  deriving DecidableEq, Repr", "opaque Observed (id : Nat) : Prop", "def Obl.claim : Obl → Prop"]
    lines.extend(f"  | .o{i} => Observed {i}" for i in range(count))
    for i in range(count):
        lines += [f"axiom r_{i} : Receipt .tested (Obl.claim .o{i})",
                  f"theorem ev_o{i} : Ev .tested (Obl.claim .o{i}) := .receipt r_{i}"]
    lines.append("def certificate : (o : Obl) → Status o.claim")
    lines.extend(f"  | .o{i} => .discharged .tested ev_o{i}" for i in range(count))
    lines += ["def ok (o : Obl) : Bool := match certificate o with",
              "  | .discharged s _ => decide (Strength.tested ≤ s)",
              "  | .notEstablished _ => false",
              "theorem tier1_ok : ∀ o, ok o = true := by intro o; cases o <;> rfl", "end Timing", "",
              f"-- G6_CERT_AXIOMS_BEGIN {NONCE}", f'#print "G6_CERT_CHECK_{NONCE}_BEGIN"', "#version"]
    lines.extend(f"#print axioms _root_.Timing.ev_o{i}" for i in range(count))
    lines += ["#print axioms _root_.Timing.certificate", "#print axioms _root_.Timing.tier1_ok",
              f'#print "G6_CERT_CHECK_{NONCE}_END"', f"-- G6_CERT_AXIOMS_END {NONCE}"]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".build/certificate-timing"))
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 10:
        parser.error("repeats must be from 1 to 10")
    try:
        lean = find_lean()
    except Refusal:
        print("not issued: Lean 4.32.0 is absent; G6 never installs Lean")
        return 2
    version_run = subprocess.run([lean, "--version"], capture_output=True, text=True, timeout=15, check=True)
    version = parse_version_flag(version_run.stdout)
    if not version or version["version"] != LEAN_VERSION:
        print("not issued: the found Lean is not 4.32.0")
        return 2
    prelude = (Path(__file__).resolve().parents[1] /
               "src/g6/completion_certificate/lean/Prelude.lean").read_text(encoding="utf-8")
    args.output.mkdir(parents=True, exist_ok=True)
    results = {"machine": {"system": platform.system(), "release": platform.release(),
                           "version": platform.version(), "architecture": platform.machine(),
                           "processor": platform.processor()}, "lean": version, "runs": []}
    for count in COUNTS:
        source = args.output / f"Certificate-{count}.lean"
        raw = certificate_source(prelude, count).encode("utf-8")
        source.write_bytes(raw)
        row = {"obligations": count, "bytes": len(raw), "lines": raw.count(b"\n"),
               "source_sha256": hashlib.sha256(raw).hexdigest(), "seconds": [], "exit_codes": []}
        for repeat in range(args.repeats):
            started = time.perf_counter()
            run = subprocess.run([lean, "--json", source.name], cwd=args.output,
                                 capture_output=True, timeout=120)
            row["seconds"].append(round(time.perf_counter() - started, 6))
            row["exit_codes"].append(run.returncode)
            (args.output / f"lean-{count}-{repeat + 1}.jsonl").write_bytes(run.stdout)
            if run.returncode:
                print(f"{count} obligations: Lean failed; timing is not a successful check")
                results["runs"].append(row)
                (args.output / "timing.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
                return 1
        results["runs"].append(row)
        print(f"{count} obligations: {row['seconds']} seconds", flush=True)
    (args.output / "timing.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
