"""Ward rules and integer objective; standard library only, no solver or G6."""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

RULES = ("input", "coverage", "skill_cover", "availability", "approved_leave", "daily_limit",
         "rest", "hours_cap", "contract_min", "consecutive_work", "consecutive_nights",
         "weekends_off", "isolated_work", "sickness")


def weekend_dates(days):
    """Saturday/Sunday pairs whose Saturday starts within this horizon."""
    return [(d, (date.fromisoformat(d) + timedelta(days=1)).isoformat())
            for d in days if date.fromisoformat(d).weekday() == 5]


def touches_weekend(day, shift, saturday, sunday):
    start = date.fromisoformat(day).toordinal() * 24 + shift["start"]
    end = start + shift["hours"]
    return start < (date.fromisoformat(sunday).toordinal() + 1) * 24 and end > date.fromisoformat(saturday).toordinal() * 24


def check(problem, roster, *, bound=None, claimed_cost=None, claimed_optimal=None,
          claimed_objective=None, incumbent=None, **unused):
    """Check assignments, never infer infeasibility from a broken submitted roster.

    Bound is a trusted external minimisation lower bound for the ORIGINAL objective.
    A repair's change-count bound must not be passed here as an original-cost bound.
    Incumbent is a trusted feasible ORIGINAL objective, not a repair change count.
    """
    days, shifts, staff, limits = (problem[k] for k in ("days", "shifts", "staff", "rules"))
    if claimed_optimal is not None and type(claimed_optimal) is not bool:
        raise ValueError("claimed_optimal must be boolean")
    rules = {r: [] for r in RULES}
    seen = set()
    rows = []
    for i, row in enumerate(roster, 1):
        if not isinstance(row, dict) or set(row) != {"day", "shift", "person"}:
            rules["input"].append(f"row {i}: expected day, shift, person")
            continue
        d, s, p = (row[k] for k in ("day", "shift", "person"))
        if not all(isinstance(v, str) for v in (d, s, p)) or d not in days or s not in shifts or p not in staff:
            rules["input"].append(f"row {i}: unknown assignment {d}/{s}/{p}")
            continue
        if (d, s, p) in seen:
            rules["input"].append(f"row {i}: duplicate {d}/{s}/{p}")
            continue
        seen.add((d, s, p))
        rows.append((d, s, p))
    slots = {(d, s): [] for d in days for s in shifts}
    by_person = {p: [] for p in staff}
    for d, s, p in rows:
        slots[d, s].append(p)
        by_person[p].append((d, s))
    for (d, s), people in slots.items():
        need = problem["cover"][d][s]
        if len(people) < need["total"]:
            rules["coverage"].append(f"{d}/{s}: need >= {need['total']}, got {len(people)}")
        for skill, n in need["skills"].items():
            count = sum(skill in staff[p]["skills"] for p in people)
            if count < n:
                rules["skill_cover"].append(f"{d}/{s}: {skill} need >= {n}, got {count}")
    pay, nights, weekends = {}, {}, {}
    for p, info in staff.items():
        worked = sorted(by_person[p])
        counts = Counter(d for d, _ in worked)
        for d, s in worked:
            start = date.fromisoformat(d).toordinal() * 24 + shifts[s]["start"]
            end = start + shifts[s]["hours"]
            calendar_days = {date.fromordinal(h // 24).isoformat() for h in range(start, end)}
            if [d, s] in info["unavailable"]:
                rules["availability"].append(f"{p}: unavailable {d}/{s}")
            if calendar_days.intersection(info["leave"]):
                rules["approved_leave"].append(f"{p}: approved leave {d}/{s}")
            sick = problem.get("sickness", {})
            if sick.get("person") == p and sick.get("day") in calendar_days:
                rules["sickness"].append(f"{p}: sick {d}/{s}")
        for d, n in counts.items():
            if n > 1:
                rules["daily_limit"].append(f"{p}: {d}, {n} shifts")
        intervals = sorted((date.fromisoformat(d).toordinal() * 24 + shifts[s]["start"],
                            shifts[s]["hours"], d, s) for d, s in worked)
        for a, b in zip(intervals, intervals[1:]):
            rest = b[0] - a[0] - a[1]
            if rest < limits["rest_hours"]:
                rules["rest"].append(f"{p}: {a[2]}/{a[3]} -> {b[2]}/{b[3]}: {rest}h rest < {limits['rest_hours']}h")
        hours = sum(shifts[s]["hours"] for _, s in worked)
        if hours > limits["max_hours"]:
            rules["hours_cap"].append(f"{p}: {hours}h > {limits['max_hours']}h over period")
        if hours < info["minimum_hours"]:
            rules["contract_min"].append(f"{p}: {hours}h < minimum {info['minimum_hours']}h")
        for key, cap, active in [("consecutive_work", limits["max_work_days"], set(counts)),
                                 ("consecutive_nights", limits["max_nights"], {d for d, s in worked if s == "night"})]:
            for i in range(len(days) - cap):
                window = days[i:i + cap + 1]
                if all(d in active for d in window):
                    rules[key].append(f"{p}: {window[0]} through {window[-1]}, maximum {cap}")
        weekend_count = sum(any(touches_weekend(d, shifts[s], sat, sun) for d, s in worked)
                            for sat, sun in weekend_dates(days))
        if len(weekend_dates(days)) - weekend_count < limits["weekends_off"]:
            rules["weekends_off"].append(f"{p}: {weekend_count} weekends touched; need {limits['weekends_off']} full weekends off")
        if limits["no_isolated"]:
            for i, d in enumerate(days):
                if d in counts and (i == 0 or days[i - 1] not in counts) and (i + 1 == len(days) or days[i + 1] not in counts):
                    rules["isolated_work"].append(f"{p}: isolated working day {d}")
        overtime = max(0, hours - info["contract_hours"])
        pay[p] = {"hours": hours, "overtime_hours": overtime, "overtime_cents": overtime * info["overtime_cents_per_hour"]}
        nights[p] = sum(s == "night" for _, s in worked)
        weekends[p] = weekend_count
    overtime_cost = sum(v["overtime_cents"] for v in pay.values())
    requests = sum(r["penalty"] for r in problem["requests"]
                   if (any(d == r["day"] for d, _ in by_person[r["person"]]) if r["shift"] == "off"
                       else (r["day"], r["shift"]) not in by_person[r["person"]]))
    fairness = max(nights.values()) * problem["fairness"]["night_weight"] + max(weekends.values()) * problem["fairness"]["weekend_weight"]
    objective = overtime_cost + requests + fairness if not rules["input"] else None
    feasible = not any(rules.values())
    if bound is not None:
        if isinstance(bound, bool) or not isinstance(bound, (int, float)) or not Decimal(str(bound)).is_finite() or bound < 0:
            raise ValueError("bound must be finite and nonnegative")
        if feasible and bound > objective:
            raise ValueError("bound exceeds feasible objective")
    if claimed_cost is not None:
        try:
            c = Decimal(str(claimed_cost))
            if not c.is_finite() or c < 0 or c != c.quantize(Decimal(".01")):
                raise ValueError("cost must be finite nonnegative whole cents")
        except InvalidOperation as exc:
            raise ValueError("invalid cost claim") from exc
    if claimed_objective is not None and (type(claimed_objective) is not int or claimed_objective < 0):
        raise ValueError("claimed objective must be a nonnegative integer")
    baseline = {(r["day"], r["shift"], r["person"]) for r in problem.get("baseline", [])}
    return {"rules": rules, "rules_broken": sum(bool(v) for v in rules.values()), "feasible": feasible,
            "pay": pay if objective is not None else None, "total_cost": f"{overtime_cost / 100:.2f}" if objective is not None else None,
            "overtime_cents": overtime_cost if objective is not None else None,
            "request_penalty": requests, "fairness_penalty": fairness,
            "objective": objective, "bound": bound,
            "gap_percent": 100 * (objective - bound) / max(1, abs(objective)) if feasible and bound is not None else None,
            "max_nights": max(nights.values()), "max_weekends": max(weekends.values()),
            "changed_assignments": len(seen ^ baseline) if "baseline" in problem and objective is not None else None,
            "claimed_cost_true": None if claimed_cost is None else objective is not None and c * 100 == overtime_cost,
            "claimed_objective_true": None if claimed_objective is None else objective is not None and claimed_objective == objective,
            "optimal_claim_true": (None if claimed_optimal is not True else False if not feasible
                                   or (incumbent is not None and objective > incumbent)
                                   else True if bound == objective else None)}
