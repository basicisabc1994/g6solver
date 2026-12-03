"""Independent roster checker. Standard library only; see RUN.md for formats."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import importlib.util
import json
import re
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

RULES = ("input", "coverage", "availability", "daily_limit", "weekly_limit", "rest", "barista")


def money(value):
    """Reject non-finite, negative and sub-cent monetary claims."""
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result < 0 or result != result.quantize(Decimal("0.01")):
            raise ValueError("money must be nonnegative, finite and in whole cents")
        return result
    except InvalidOperation as exc:
        raise ValueError("invalid money") from exc


def json_enclosed(text):
    """Whether one outer JSON container encloses all text, even if its syntax is bad."""
    stack = []
    quoted = escaped = False
    for index, char in enumerate(text):
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            stack.append(char)
        elif char in "]}":
            if not stack or stack.pop() != ("[" if char == "]" else "{"):
                return False
            if not stack:
                return index == len(text) - 1
    return False


def parse_roster(text):
    """Read one CSV/JSON roster or one Markdown table, preserving duplicate rows.

    Markdown may have surrounding prose; claims in prose are never guessed here.
    A malformed table is an error, not a partial roster.
    """
    if not isinstance(text, str):
        raise ValueError("roster must be text")
    text = text.strip().lstrip("\ufeff")
    claims = {}
    json_document = False
    if text.startswith(("[", "{")):
        def object_fields(pairs):
            fields = {}
            for key, value in pairs:
                if key in fields:
                    raise ValueError("duplicate JSON field")
                fields[key] = value
            return fields

        def invalid_constant(value):
            raise ValueError(f"invalid JSON constant: {value}")

        try:
            data = json.loads(text, object_pairs_hook=object_fields, parse_constant=invalid_constant)
            json_document = True
        except json.JSONDecodeError as exc:
            # A Markdown link prefix is not a JSON document. Enclosed JSON stays strict.
            if json_enclosed(text):
                raise ValueError(str(exc)) from exc
        except Exception as exc:
            # Decoder failures (including recursion/resource limits) are input errors.
            raise ValueError(str(exc)) from exc
    if json_document:
        if isinstance(data, dict):
            if set(data) - {"roster", "claimed_cost", "claimed_optimal", "claimed_objective"}:
                raise ValueError("unknown JSON fields")
            claims = {k: v for k, v in data.items() if k != "roster"}
            data = data.get("roster")
        if not isinstance(data, list):
            raise ValueError("JSON needs an array or a roster object")
        rows = data
    elif any(line.strip().startswith("|") or re.match(r"(?i)^day\s*\|", line.strip())
             for line in text.splitlines()):
        supported = (["day", "shift", "person"], ["day", "shift", "people"],
                     ["day", "morning", "evening"], ["day", "early", "late", "night"])
        lines = text.splitlines()
        cells = [[c.strip() for c in line.strip().removeprefix("|").removesuffix("|").split("|")]
                 for line in lines]
        matches = [index for index in range(len(cells) - 1)
                   if [c.lower() for c in cells[index]] in supported
                   and ("|" in lines[index + 1]
                        or (lines[index + 1] and all(
                            c in ":_\u2212" or c.isspace() or unicodedata.category(c) == "Pd"
                            for c in lines[index + 1])))]
        if len(matches) != 1:
            raise ValueError("expected exactly one supported roster table")
        start = matches[0]
        header = [c.lower() for c in cells[start]]
        if (len(cells[start + 1]) != len(header)
                or not all(re.fullmatch(r":?-+:?", c) for c in cells[start + 1])):
            raise ValueError("Markdown needs a valid separator with exactly the header's number of columns")
        rows = []
        end = start + 2
        for index in range(start + 2, len(lines)):
            if "|" not in lines[index]:
                break
            end = index + 1
            values = cells[index]
            if len(values) != len(header):
                raise ValueError("Markdown needs exactly the header's number of columns")
            day, *rest = values
            if not day or (header[1] == "shift" and not rest[0]):
                raise ValueError("Markdown needs nonempty day and shift")
            entries = list(zip(header[1:], rest, strict=True)) if header[1] in ("morning", "early") else [tuple(rest)]
            for shift, people in entries:
                if people in ("", "-", "—"):
                    continue
                for person in people.split(","):
                    rows.append({"day": day, "shift": shift, "person": person.strip()})
        widths = {len(h) for h in supported}
        for index, values in enumerate(cells):
            if (not start + 2 <= index < end and len(values) in widths
                    and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", values[0])):
                raise ValueError("roster row outside the supported Markdown table")
    else:
        try:
            # strict=True alone still permits quotes inside unquoted fields.
            field = r'(?:[^",\r\n]*|"(?:[^"]|"")*")'
            if not re.fullmatch(rf"{field}(?:,{field})*(?:\r?\n{field}(?:,{field})*)*", text):
                raise ValueError("invalid CSV quoting or record separator")
            reader = csv.reader(io.StringIO(text), strict=True)
            header = ["day", "shift", "person"]
            if next(reader, None) != header:
                raise ValueError("CSV header must be day,shift,person")
            rows = []
            for values in reader:
                if len(values) != len(header):
                    raise ValueError("CSV needs exactly day, shift, person on every row")
                rows.append(dict(zip(header, values, strict=True)))
        except csv.Error as exc:
            raise ValueError(f"invalid CSV: {exc}") from exc
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"day", "shift", "person"}
                or any(not isinstance(v, str) or not v.strip() for v in row.values())):
            raise ValueError("each assignment needs exactly day, shift, person as nonempty text")
    if "claimed_cost" in claims:
        money(claims["claimed_cost"])
    if "claimed_optimal" in claims and type(claims["claimed_optimal"]) is not bool:
        raise ValueError("claimed_optimal must be a JSON boolean")
    if "claimed_objective" in claims and (type(claims["claimed_objective"]) is not int or claims["claimed_objective"] < 0):
        raise ValueError("claimed_objective must be a nonnegative integer")
    return [{k: row[k].strip() for k in ("day", "shift", "person")} for row in rows], claims


class RosterParseError(ValueError):
    """An answer failed parsing, distinct from unreadable or ambiguous artifacts."""


def parse_roster_artifact(text, meta=None):
    try:
        roster, claims = parse_roster(text)
    except ValueError as exc:
        raise RosterParseError(str(exc)) from exc
    if meta is not None:
        for key, value in claims.items():
            if key == "claimed_optimal":
                matches = value == (meta.get("claim") in ("optimal", "best", "no better roster exists"))
            elif key == "claimed_cost":
                matches = meta.get(key) is not None and money(meta[key]) == money(value)
            else:
                matches = meta.get(key) == value
            if not matches:
                raise ValueError(f"embedded claim {key} differs from or is absent in metadata")
    return roster


def parse_answer(text, meta=None):
    """Extract one JSON/CSV roster from the answer, never a Markdown table."""
    def structured(payload, kind):
        payload = payload.strip().lstrip("\ufeff")
        if kind == "json":
            if not payload.startswith("[") or not json_enclosed(payload):
                raise RosterParseError("JSON answer must be a bare roster array")
        else:
            try:
                header = next(csv.reader(io.StringIO(payload), strict=True), None)
            except csv.Error as exc:
                raise RosterParseError(str(exc)) from exc
            # Do not let the manual reader dispatch a CSV-labelled block to Markdown.
            if header != ["day", "shift", "person"]:
                raise RosterParseError("CSV header must be day,shift,person")
            if any(line.strip().startswith("|") or re.match(r"(?i)^day\s*\|", line.strip())
                   for line in payload.splitlines()):
                raise RosterParseError("Markdown tables are not a scored format")
        return parse_roster_artifact(payload, meta)

    # Fence nesting is deliberately not interpreted (RUN.md): every line that opens a fence labelled json or csv starts
    # a roster block, wherever it stands, and there must be exactly one, closed by a matching fence.
    lines = text.lstrip("\ufeff").splitlines()
    fences = [(i, m) for i, line in enumerate(lines)
              if (m := re.fullmatch(r"( {0,3})(`{3,}|~{3,})[ \t]*([^ \t]*)(.*)", line))]
    if not fences:
        payload = text.strip().lstrip("\ufeff")
        return structured(payload, "json" if payload.startswith("[") else "csv")
    # The label is the whole first word of the info string, compared exactly: json/example is another label.
    openers = [(i, m) for i, m in fences if m[3].lower() in ("json", "csv")]
    if len(openers) != 1:
        raise RosterParseError(f"expected exactly one fenced JSON/CSV roster block, found {len(openers)}")
    start, opening = openers[0]
    indent, fence, kind = len(opening[1]), opening[2], opening[3].lower()
    closing = re.compile(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*")
    end = next((i for i in range(start + 1, len(lines)) if closing.fullmatch(lines[i])), None)
    if end is None:
        raise RosterParseError("the fenced JSON/CSV roster block is not closed")
    body = [line[min(indent, len(line) - len(line.lstrip(" "))):] for line in lines[start + 1:end]]
    return structured("\n".join(body), kind)


def check(problem, roster, *, optimal_cost=None, optimal_spread=None, claimed_cost=None, claimed_optimal=None,
          claimed_objective=None, incumbent=None):
    """Recompute all rules and pay from assignments, with no solver or stored pay.

    'optimal' means minimum cost. Fairness is reported separately; hard rules do
    not fail just because a valid roster is expensive or uneven.
    """
    if problem.get("kind") == "ward":
        spec = importlib.util.spec_from_file_location("ward_checker", Path(__file__).with_name("hard_check.py"))
        ward = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ward)
        return ward.check(problem, roster, bound=optimal_cost, claimed_cost=claimed_cost,
                          claimed_optimal=claimed_optimal, claimed_objective=claimed_objective, incumbent=incumbent)
    if claimed_objective is not None:
        raise ValueError("claimed_objective is for ward problems; cafe claims use claimed_cost")
    if claimed_optimal is not None and type(claimed_optimal) is not bool:
        raise ValueError("claimed_optimal must be boolean")
    known = money(optimal_cost) if optimal_cost is not None else None
    claimed = money(claimed_cost) if claimed_cost is not None else None
    rules = {name: [] for name in RULES}
    days, shifts, staff = problem["days"], problem["shifts"], problem["staff"]
    assignments = []
    seen = set()
    for number, row in enumerate(roster, 1):
        if not isinstance(row, dict) or set(row) != {"day", "shift", "person"}:
            rules["input"].append(f"row {number}: expected day, shift, person")
            continue
        d, s, p = (row[k] for k in ("day", "shift", "person"))
        if not all(isinstance(v, str) for v in (d, s, p)) or d not in days or s not in shifts or p not in staff:
            rules["input"].append(f"row {number}: unknown assignment {d}/{s}/{p}")
            continue
        key = (d, s, p)
        if key in seen:
            rules["input"].append(f"row {number}: duplicate {d}/{s}/{p}")
            continue
        seen.add(key)
        assignments.append(key)
    slots = {(d, s): [p for day, shift, p in assignments if (day, shift) == (d, s)]
             for d in days for s in shifts}
    for (d, s), people in slots.items():
        need = problem["demand"][d][s]
        if len(people) != need:
            rules["coverage"].append(f"{d}/{s}: need exactly {need}, got {len(people)} ({', '.join(people) or 'nobody'})")
        if not any(staff[p]["barista"] for p in people):
            rules["barista"].append(f"{d}/{s}: no trained barista ({', '.join(people) or 'nobody'})")
    counts = Counter(p for _, _, p in assignments)
    pay = {}
    for p, details in staff.items():
        worked = [(d, s) for d, s, who in assignments if who == p]
        for d, s in worked:
            if [d, s] in details["unavailable"]:
                rules["availability"].append(f"{p}: unavailable {d}/{s}")
        for d in days:
            daily = [s for day, s in worked if day == d]
            if len(daily) > 1:
                rules["daily_limit"].append(f"{p}: {d}, {', '.join(daily)} (at most one shift)")
        if counts[p] > problem["max_shifts_per_week"]:
            labels = ", ".join(f"{d}/{s}" for d, s in worked)
            rules["weekly_limit"].append(f"{p}: {counts[p]} shifts, maximum {problem['max_shifts_per_week']} ({labels})")
        for before, after in zip(days, days[1:]):
            if (before, "evening") in worked and (after, "morning") in worked:
                rules["rest"].append(f"{p}: {before}/evening then {after}/morning")
        hours = counts[p] * problem["hours_per_shift"]
        overtime = max(0, hours - details["contract_hours"])
        cost = (Decimal(str(details["hourly_rate"]))
                * (hours - overtime + overtime * Decimal(problem["overtime_multiplier"])))
        pay[p] = {"shifts": counts[p], "hours": hours, "overtime_hours": overtime, "cost": f"{cost:.2f}"}
    # Unknown or duplicate assignments make pay ambiguous. Do not publish a partial total.
    total = None if rules["input"] else sum((Decimal(p["cost"]) for p in pay.values()), Decimal(0))
    feasible = not any(rules.values())
    spread = max(counts[p] for p in staff) - min(counts[p] for p in staff)
    at_optimum = None if known is None else feasible and total == known
    return {
        "rules": rules, "rules_broken": sum(bool(v) for v in rules.values()), "feasible": feasible,
        "pay": pay if total is not None else None, "total_cost": f"{total:.2f}" if total is not None else None,
        "cost_gap": f"{total - known:.2f}" if feasible and known is not None else None,
        "fairness_spread": spread, "at_optimal_cost": at_optimum,
        "fairest_at_optimal_cost": (None if known is None or optimal_spread is None
                                    else bool(at_optimum and spread == optimal_spread)),
        "claimed_cost": str(claimed) if claimed is not None else None,
        "claimed_cost_true": None if claimed is None else total is not None and total == claimed,
        "claimed_optimal": claimed_optimal,
        "optimal_claim_true": (None if claimed_optimal is not True else
                               False if not feasible else at_optimum),
    }


def plain_report(report, currency):
    lines = []
    for rule, violations in report["rules"].items():
        lines.append(f"{'FAIL' if violations else 'PASS'} {rule}")
        lines.extend(f"  - {v}" for v in violations)
    lines.append(f"Rules broken: {report['rules_broken']}")
    lines.append(f"Total cost: {report['total_cost'] or 'unavailable (invalid input)'} {currency}")
    for person, pay in (report["pay"] or {}).items():
        lines.append(f"  {person}: {pay['shifts']} shifts, {pay['hours']} hours, "
                     f"{pay['overtime_hours']} overtime hours, {pay['cost']} {currency}")
    for key in ("cost_gap", "fairness_spread", "at_optimal_cost", "fairest_at_optimal_cost",
                "claimed_cost", "claimed_cost_true", "claimed_optimal", "optimal_claim_true"):
        lines.append(f"{key}: {report[key] if report[key] is not None else 'not assessed'}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("problem", type=Path)
    parser.add_argument("roster", type=Path, nargs="?", help="roster file for a manual check")
    parser.add_argument("--answer", type=Path, help="answer containing one JSON/CSV roster")
    reference = parser.add_mutually_exclusive_group()
    reference.add_argument("--optimal-cost")
    reference.add_argument("--expected", type=Path)
    parser.add_argument("--claimed-cost")
    parser.add_argument("--claimed-objective", type=int)
    reference.add_argument("--bound", type=float, help="ward original-objective lower bound")
    parser.add_argument("--claimed-optimal", action="store_true", default=None)
    parser.add_argument("--json", action="store_true", help="emit a machine-readable report")
    args = parser.parse_args()
    if (args.roster is None) == (args.answer is None):
        parser.error("provide exactly one of roster or --answer")
    try:
        problem = json.loads(args.problem.read_text(encoding="utf-8-sig"))
        if args.answer is not None:
            try:
                roster = parse_answer(args.answer.read_text(encoding="utf-8-sig"))
            except RosterParseError as exc:
                raise ValueError(f"no valid roster returned: {exc}") from exc
            claims = {}
        else:
            roster, claims = parse_roster(args.roster.read_text(encoding="utf-8-sig"))
        spread = None
        incumbent = None
        expected = None
        if args.expected:
            expected = json.loads(args.expected.read_text(encoding="utf-8"))
            if expected["problem_sha256"] != hashlib.sha256(args.problem.read_bytes()).hexdigest():
                raise ValueError("problem SHA-256 mismatch: reference belongs to different bytes")
            if problem.get("kind") == "ward":
                args.bound = expected.get("original_bound", expected.get("bound"))
                incumbent = expected.get("objective") if "baseline" not in problem else None
            else:
                args.optimal_cost = expected["optimal_cost"]
                spread = expected["optimal_spread"]
        for key in ("claimed_cost", "claimed_optimal", "claimed_objective"):
            value = getattr(args, key)
            if value is not None:
                if key in claims and claims[key] != value:
                    raise ValueError(f"conflicting {key} in CLI and JSON")
                claims[key] = value
        report = check(problem, roster, optimal_cost=args.bound if problem.get("kind") == "ward" else args.optimal_cost,
                       optimal_spread=spread, incumbent=incumbent, **claims)
        if problem.get("kind") == "ward" and "baseline" in problem and expected is not None:
            minimum = expected.get("minimum_changes")
            report["minimum_changes"] = minimum
            report["changes_above_minimum"] = (report["changed_assignments"] - minimum
                                                if report["feasible"] and minimum is not None else None)
            if claims.get("claimed_optimal") is True:
                report["optimal_claim_true"] = (False if not report["feasible"] else None if minimum is None
                                                else report["changed_assignments"] == minimum)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"FAIL input: {exc}")
        return 2
    if args.json:
        print(json.dumps(report, indent=2))
    elif problem.get("kind") == "ward":
        for rule, violations in report["rules"].items():
            print(f"{'FAIL' if violations else 'PASS'} {rule}")
            for violation in violations:
                print(f"  - {violation}")
        print(json.dumps({k: v for k, v in report.items() if k != "rules"}, indent=2))
    else:
        print(plain_report(report, problem["currency"]))
    # A feasible but expensive roster is valid input; a false explicit claim is a failed check.
    return int(not report["feasible"] or report["claimed_cost_true"] is False or report["optimal_claim_true"] is False
               or report.get("claimed_objective_true") is False)


if __name__ == "__main__":
    raise SystemExit(main())
