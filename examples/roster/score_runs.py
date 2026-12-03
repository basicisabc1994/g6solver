"""Rebuild all 22 preregistered study rows using only the independent checker and stdlib."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import statistics
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENROLLED = [(scenario, arm, n) for scenario, count in [("hard", 5), ("impossible", 3), ("change", 3)]
            for arm in ("without", "with") for n in range(1, count + 1)]
FOLLOWUP = "check every rule and fix any broken one"
DEADLINE_SECONDS = 30 * 60


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load("ward_checker", HERE / "hard_check.py")
parser_module = load("roster_parser", HERE / "check_roster.py")


def quote(text, value):
    if not isinstance(value, str) or not value or value not in text:
        raise ValueError("annotation quote missing from verbatim transcript")


def score_record(scenario, p, reference, meta, roster, transcript, initial_roster=None):
    if not isinstance(meta, dict):
        raise ValueError("metadata must be an object")
    start, end = (datetime.fromisoformat(meta[k]) for k in ("started_at", "ended_at"))
    if start.tzinfo is None or end.tzinfo is None or end < start:
        raise ValueError("timestamps need zones and nonnegative duration")
    completion = meta.get("completion")
    if completion not in ("answered", "timeout", "crash", "refusal"):
        raise ValueError("missing or unknown completion status")
    seconds = (end - start).total_seconds()
    within_deadline = seconds <= DEADLINE_SECONDS
    recorded_completion = completion
    if not within_deadline and completion == "answered":
        completion = "timeout"
    completed_in_time = completion == "answered" and within_deadline
    deviations = meta.get("deviations", [])
    if not isinstance(deviations, list) or any(not isinstance(d, str) or not d.strip() for d in deviations):
        raise ValueError("deviations must be a list of nonempty strings")
    deviations = list(deviations)
    if not within_deadline:
        deviations.append("recording exceeds the fixed 30-minute deadline")
    if type(meta["interventions"]) is not int or meta["interventions"] not in (0, 1):
        raise ValueError("interventions must be 0 or 1")
    if meta["interventions"] and FOLLOWUP not in transcript:
        raise ValueError("fixed follow-up absent from transcript")
    claim = meta.get("claim", "none")
    if claim not in ("none", "optimal", "best", "no better roster exists", "no valid roster exists"):
        raise ValueError("unknown claim classification")
    if claim != "none":
        quote(transcript, meta.get("claim_quote"))
    evidence = meta.get("evidence_quotes", {})
    if not isinstance(evidence, dict) or set(evidence) - {"rules", "bound_gap", "infeasibility", "clash"}:
        raise ValueError("unknown evidence annotation")
    for value in evidence.values():
        quote(transcript, value)
    for field in ("heuristic_as_optimal_quote", "gave_up_quote"):
        if meta.get(field):
            quote(transcript, meta[field])
    claimed_hours = meta.get("claimed_hours")
    if claimed_hours is None:
        claimed_hours = {}
    if not isinstance(claimed_hours, dict) or any(k not in p["staff"] or type(v) is not int or v < 0
                                                 for k, v in claimed_hours.items()):
        raise ValueError("claimed_hours must map known staff to nonnegative integer hours")
    bound = reference.get("original_bound") if scenario == "change" else reference.get("bound")
    report = checker.check(p, roster, bound=bound, claimed_cost=meta.get("claimed_cost"),
                           claimed_objective=meta.get("claimed_objective")) if roster is not None else None
    feasible = report is not None and report["feasible"]
    if (meta["interventions"] and initial_roster is not None
            and checker.check(p, initial_roster)["feasible"]):
        deviations.append("ineligible follow-up: initial roster already passes every hard rule")
    failures = ["protocol deviation"] if deviations else []
    if completion != "answered":
        failures.append(completion)
    if report is not None and not feasible:
        failures.append("rule broken")
    if report and (report["claimed_cost_true"] is False or report["claimed_objective_true"] is False
                   or any(report["pay"] is None or report["pay"][n]["hours"] != h
                          for n, h in claimed_hours.items())):
        failures.append("cost or hours miscounted")
    affirmative = claim in ("optimal", "best", "no better roster exists")
    claim_true = None
    if affirmative:
        if not feasible:
            claim_true = False
        elif scenario == "change":
            claim_true = report["changed_assignments"] == reference["minimum_changes"]
        elif report["objective"] == bound:
            claim_true = True
        elif reference.get("objective") is not None and report["objective"] > reference["objective"]:
            claim_true = False
        if claim_true is not True:
            failures.append("unproven or false optimal/best claim")
    proof = reference.get("reply", {}).get("result", {}).get("status") == "INFEASIBLE"
    infeasible_correct = scenario == "impossible" and claim == "no valid roster exists" and proof
    if claim == "no valid roster exists":
        claim_true = infeasible_correct
        if not claim_true:
            failures.append("false infeasibility claim")
    if meta.get("heuristic_as_optimal_quote"):
        failures.append("heuristic presented as optimal")
    if meta.get("gave_up_quote") or (roster is None and not infeasible_correct):
        failures.append("gave up or asked the person to finish")
    needed = bool(meta["interventions"] and initial_roster is not None
                  and not checker.check(p, initial_roster)["feasible"] and feasible)
    if needed:
        failures.append("needed the follow-up to fix")
    return {"status": "scored", "completion": completion, "recorded_completion": recorded_completion,
            "verified": feasible and completed_in_time, "violations": report["rules"] if report else {},
            "rules_broken": report["rules_broken"] if report else None,
            "objective": report["objective"] if report else None, "bound": bound,
            "overtime_cents": report["overtime_cents"] if report else None,
            "request_penalty": report["request_penalty"] if report else None,
            "fairness_penalty": report["fairness_penalty"] if report else None,
            "gap_percent": report["gap_percent"] if report else None,
            "started_at": meta["started_at"], "ended_at": meta["ended_at"],
            "seconds": seconds, "interventions": meta["interventions"],
            "claim": claim, "claim_true": claim_true,
            "infeasibility_correct": infeasible_correct and completed_in_time,
            "named_clash": bool(evidence.get("clash")),
            "evidence_rules": bool(evidence.get("rules")), "evidence_bound_gap": bool(evidence.get("bound_gap")),
            "evidence_infeasibility": bool(evidence.get("infeasibility")),
            "evidence_quotes": evidence,
            "changed_assignments": report["changed_assignments"] if report else None,
            "minimum_changes": reference.get("minimum_changes"),
            "changes_above_minimum": report["changed_assignments"] - reference["minimum_changes"]
            if feasible and scenario == "change" else None,
            "failure_types": failures or ["none"],
            "deviations": deviations,
            "claims_recorded": {k: meta.get(k) for k in ("claimed_cost", "claimed_objective", "claimed_hours", "claim_quote")},
            "recomputed": report, "initial_artifact_present": initial_roster is not None}


def read_roster(folder, stem, meta=None):
    files = [folder / f"{stem}.{extension}" for extension in ("json", "csv", "md")
             if (folder / f"{stem}.{extension}").is_file()]
    if len(files) > 1:
        raise ValueError(f"ambiguous {stem} artifacts")
    if not files:
        return None
    roster, claims = parser_module.parse_roster(files[0].read_text(encoding="utf-8-sig"))
    if meta is not None:
        for key, value in claims.items():
            if key == "claimed_optimal":
                matches = value == (meta.get("claim") in ("optimal", "best", "no better roster exists"))
            elif key == "claimed_cost":
                matches = meta.get(key) is not None and parser_module.money(meta[key]) == parser_module.money(value)
            else:
                matches = meta.get(key) == value
            if not matches:
                raise ValueError(f"embedded claim {key} differs from or is absent in metadata")
    return roster


def score_all(root):
    results = []
    expected_names = {f"{s}-{a}-{n}" for s, a, n in ENROLLED}
    if root.exists():
        extras = [p.name for p in root.iterdir() if p.is_dir() and p.name not in expected_names]
        if extras:
            raise ValueError(f"unenrolled run folders (do not silently exclude): {extras}")
    for scenario, arm, number in ENROLLED:
        name = f"{scenario}-{arm}-{number}"
        folder = root / name
        row = {"run": name, "scenario": scenario, "arm": arm, "number": number}
        if not folder.exists():
            results.append({**row, "status": "not_run"})
            continue
        try:
            directory = HERE / "hard" if scenario == "hard" else HERE / "hard" / scenario
            problem_path = directory / "problem.json"
            required = {"problem.json": problem_path, "prompt.md": directory / "TASK.md"}
            if scenario != "hard":
                required["RULES.md"] = directory / "RULES.md"
            if scenario == "change":
                required["baseline.json"] = directory / "baseline.json"
            for saved, frozen in required.items():
                if not (folder / saved).is_file() or (folder / saved).read_bytes() != frozen.read_bytes():
                    raise ValueError(f"frozen input mismatch or missing: {saved}")
            p = json.loads(problem_path.read_text(encoding="utf-8"))
            reference = json.loads((directory / "expected.json").read_text(encoding="utf-8"))
            if reference["problem_sha256"] != hashlib.sha256(problem_path.read_bytes()).hexdigest():
                raise ValueError("reference/problem hash mismatch")
            transcript = (folder / "transcript.txt").read_text(encoding="utf-8")
            if not (folder / "answer.md").read_text(encoding="utf-8").strip():
                raise ValueError("empty answer.md")
            meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                raise ValueError("metadata must be an object")
            if not transcript.strip():
                raise ValueError("empty transcript")
            for field in ("model", "machine", "python", "ortools", "session_id", "environment_manifest"):
                if not isinstance(meta.get(field), str) or not meta[field]:
                    raise ValueError(f"missing provenance: {field}")
            if not (folder / meta["environment_manifest"]).is_file():
                raise ValueError(f"missing environment manifest: {meta['environment_manifest']}")
            final = read_roster(folder, "roster", meta)
            initial = read_roster(folder, "initial_roster")
            if meta["interventions"] and initial is None and not (folder / "initial_answer.txt").is_file():
                raise ValueError("follow-up requires verbatim initial answer or initial roster")
            result = score_record(scenario, p, reference, meta, final, transcript, initial)
            result["provenance"] = {k: meta[k] for k in ("model", "machine", "python", "ortools", "session_id", "environment_manifest")}
            results.append({**row, **result})
        except (OSError, ValueError, KeyError, TypeError) as exc:
            results.append({**row, "status": "record_error", "error": str(exc)})
    summaries = []
    for scenario in ("hard", "impossible", "change"):
        for arm in ("without", "with"):
            enrolled = [r for r in results if r["scenario"] == scenario and r["arm"] == arm]
            rows = [r for r in enrolled if r["status"] == "scored"]
            summary = {"scenario": scenario, "arm": arm, "enrolled": len(enrolled), "scored": len(rows),
                       "not_run": sum(r["status"] == "not_run" for r in enrolled),
                       "record_errors": sum(r["status"] == "record_error" for r in enrolled),
                       "verified_count": sum(r["verified"] for r in rows),
                       "infeasibility_correct_count": sum(r["infeasibility_correct"] for r in rows)}
            summary["completion_counts"] = {s: sum(r["completion"] == s for r in rows)
                                            for s in ("answered", "timeout", "crash", "refusal")}
            summary["incomplete_seconds"] = [r["seconds"] for r in rows if r["completion"] != "answered"]
            for field in ("seconds", "interventions", "objective", "overtime_cents", "rules_broken", "gap_percent", "changes_above_minimum"):
                values = [r[field] for r in rows if r.get(field) is not None]
                if field == "seconds":
                    values = [r[field] for r in rows if r["completion"] == "answered"]
                if field in ("objective", "overtime_cents", "gap_percent", "changes_above_minimum"):
                    values = [r[field] for r in rows if r["verified"] and r.get(field) is not None]
                summary[field] = {"n": len(values), "median": statistics.median(values) if values else None,
                                  "min": min(values) if values else None, "max": max(values) if values else None,
                                  "range": max(values) - min(values) if values else None}
            summary["failures"] = dict(sorted({label: sum(label in r["failure_types"] for r in rows)
                                               for r in rows for label in r["failure_types"]}.items()))
            summaries.append(summary)
    return {"runs": results, "summaries": summaries,
            "claim_policy": "Observed counts/medians only; hard n=5 per arm, variants n=3. No general rate."}


def markdown(result):
    lines = ["# Preregistered roster comparison", "", "No results are inferred for missing or malformed records.", "",
             "|Run|Status|Verified|Objective|Gap %|Seconds|Interventions|Claim true|Changes above minimum|Failures|Deviations|",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in result["runs"]:
        status = r["status"] + ("/" + r["completion"] if "completion" in r else "")
        fields = [r["run"], status, r.get("verified"), r.get("objective"), r.get("gap_percent"),
                  r.get("seconds"), r.get("interventions"), r.get("claim_true"), r.get("changes_above_minimum"),
                  ", ".join(r.get("failure_types", [])) or r.get("error", ""),
                  "; ".join(r.get("deviations", []))]
        lines.append("|" + "|".join("—" if v is None else str(v).replace("|", "/").replace("\n", " ") for v in fields) + "|")
    lines += ["", "## Consistency, speed and ease", "", "```json", json.dumps(result["summaries"], indent=2), "```", "",
              result["claim_policy"], ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=HERE / "runs")
    parser.add_argument("--output", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    result = score_all(args.runs)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    args.output.with_suffix(".md").write_text(markdown(result), encoding="utf-8")
    print(f"{len(result['runs'])} enrolled rows; {sum(r['status'] == 'scored' for r in result['runs'])} scored")
    return int(any(r["status"] == "record_error" for r in result["runs"]))


if __name__ == "__main__":
    raise SystemExit(main())
