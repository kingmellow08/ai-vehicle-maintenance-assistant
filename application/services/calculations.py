"""Deterministic calculations. The LLM never does arithmetic on money or mileage (CLAUDE.md principle 4).

Pure functions: no boto3, no clock (today is passed in), fully unit-testable.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from application.models.domain import MaintenanceRecord, Reminder, ServiceType
from application.services.schedules import Schedule, service_type_of

CENT = Decimal("0.01")
SERVICE_MATCH_TOLERANCE_MI = 1_000  # a service done up to 1,000 mi before a milestone counts for it


def expense_summary(records: list[MaintenanceRecord], start: date, end: date) -> dict:
    """Totals per currency (never mixed), per service type, and the record count, for start..end inclusive."""
    if start > end:
        raise ValueError("start must be <= end")
    in_range = [r for r in records if start <= r.service_date <= end]
    totals: dict[str, Decimal] = defaultdict(Decimal)
    by_type: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for r in in_range:
        totals[r.currency] += r.cost
        by_type[r.service_type.value][r.currency] += r.cost
    q = lambda v: str(v.quantize(CENT, ROUND_HALF_UP))  # noqa: E731
    return {
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "record_count": len(in_range),
        "totals": {cur: q(v) for cur, v in sorted(totals.items())},
        "by_service_type": {st: {cur: q(v) for cur, v in curs.items()} for st, curs in sorted(by_type.items())},
        "note": "Totals are computed from your recorded maintenance only; amounts in different currencies are not combined.",
    }


def upcoming_maintenance(
    schedule: Schedule | None,
    current_mileage: int,
    records: list[MaintenanceRecord],
    open_reminders: list[Reminder],
    today: date,
    engine: str | None = None,
    lookahead_miles: int = 5_000,
) -> dict:
    """Next scheduled services (cited) + tracked items whose most recent milestone has no matching record."""
    reminders = [
        {
            "service_type": r.service_type.value,
            "due_date": r.due_date.isoformat() if r.due_date else None,
            "due_mileage": r.due_mileage,
            "overdue": bool((r.due_date and r.due_date < today) or (r.due_mileage is not None and r.due_mileage <= current_mileage)),
            "note": r.note,
        }
        for r in open_reminders
    ]
    if schedule is None or schedule.schedule_type != "interval":
        return {
            "schedule_available": False,
            "schedule_type": schedule.schedule_type if schedule else "unknown",
            "guidance": (schedule.rule if schedule else "No verified manufacturer schedule is available for this vehicle.")
            + " Do not estimate intervals; follow the vehicle's indicator or the owner's manual.",
            "citation": schedule.citation(schedule.source_pages) if schedule else None,
            "your_reminders": reminders,
        }

    # due soon: the next milestone(s) after the current mileage, within the lookahead window (at least one)
    ahead = [i for i in schedule.intervals if i.miles > current_mileage]
    window = [i for i in ahead if i.miles <= current_mileage + lookahead_miles] or ahead[:1]
    due_soon = [
        {
            "at_miles": i.miles,
            "or_months": i.months,
            "miles_remaining": i.miles - current_mileage,
            "items": i.items_for_engine(engine),
            "notes": list(i.notes),
            "citation": schedule.citation(i.page),
        }
        for i in window
    ]

    # possibly overdue: for each tracked service type, the most recent milestone <= current mileage that lists it,
    # with no record of that type at or after (milestone - tolerance).
    last_done: dict[ServiceType, int] = {}
    for r in records:
        last_done[r.service_type] = max(last_done.get(r.service_type, -1), r.mileage)
    latest_milestone: dict[ServiceType, tuple[int, int, str]] = {}
    for i in schedule.intervals:
        if i.miles > current_mileage:
            break
        for item in i.items_for_engine(engine):
            st = service_type_of(item)
            if st:
                latest_milestone[st] = (i.miles, i.page, item)
    overdue = []
    for st, (miles, page, item) in sorted(latest_milestone.items(), key=lambda kv: kv[1][0]):
        done = last_done.get(st)
        if done is None or done < miles - SERVICE_MATCH_TOLERANCE_MI:
            overdue.append(
                {
                    "service_type": st.value,
                    "item": item,
                    "scheduled_at_miles": miles,
                    "last_recorded_at_miles": done,
                    "citation": schedule.citation(page),
                }
            )
    return {
        "schedule_available": True,
        "current_mileage": current_mileage,
        "rule": schedule.rule,
        "due_soon": due_soon,
        "possibly_overdue": overdue,
        "your_reminders": reminders,
        "schedule_status": schedule.status,
        "caveat": "'possibly_overdue' only means no matching service is recorded in this app; it may have been done elsewhere.",
    }


def scheduled_at(schedule: Schedule | None, miles: int, engine: str | None = None) -> dict:
    """Exact lookup: the manufacturer's service list for a specific mileage (or the first milestone after it)."""
    if schedule is None or schedule.schedule_type != "interval":
        return {
            "schedule_available": False,
            "guidance": (schedule.rule if schedule else "No verified manufacturer schedule for this vehicle.")
            + " Do not estimate intervals.",
        }
    match = next((i for i in schedule.intervals if i.miles >= miles), None)
    if match is None:
        last = schedule.intervals[-1]
        return {
            "schedule_available": True,
            "found": False,
            "message": f"The documented schedule ends at {last.miles} miles ({schedule.citation(last.page)}).",
        }
    return {
        "schedule_available": True,
        "found": True,
        "requested_miles": miles,
        "at_miles": match.miles,
        "exact_match": match.miles == miles,
        "or_months": match.months,
        "items": match.items_for_engine(engine),
        "notes": list(match.notes),
        "inspect": list(match.inspect),
        "special_conditions": match.special_conditions,
        "citation": schedule.citation(match.page),
        "rule": schedule.rule,
        "schedule_status": schedule.status,
    }
