"""Tool logic shared by the local Strands tools (dev) and the Gateway Lambda handlers (hosted).

Every function takes plain arguments and returns a JSON-serialisable dict. Expected domain errors are returned as
{"error": ...} results the model can explain; they are never raised to the caller.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date

from pydantic import ValidationError

from application.models.domain import ActionType, ServiceType
from application.services.actions import ActionRejected, propose_action
from application.services.calculations import expense_summary, scheduled_at, upcoming_maintenance
from application.services.nhtsa import RecallLookupError, fetch_recalls
from application.services.repositories import Repositories, VehicleNotFound
from application.services.schedules import load_schedule


def safe(fn: Callable[..., dict]) -> Callable[..., dict]:
    def wrapper(*a, **kw) -> dict:
        try:
            return fn(*a, **kw)
        except VehicleNotFound:
            return {"error": "vehicle_not_found", "message": "No such vehicle for this user."}
        except ValidationError as e:
            return {"error": "invalid_input", "details": json.loads(e.json(include_url=False, include_input=False))}
        except (ActionRejected, ValueError, KeyError, TypeError) as e:
            return {"error": "rejected", "message": str(e)}
        except RecallLookupError as e:
            return {"error": "recall_lookup_failed", "message": str(e)}

    return wrapper


def _d(v: str | None) -> date | None:
    return date.fromisoformat(v) if v else None


@safe
def get_vehicle_profile(repos: Repositories, user_id: str, vehicle_id: str) -> dict:
    v = repos.get_vehicle(user_id, vehicle_id)
    return json.loads(v.model_dump_json(exclude={"user_id"})) | {"display_name": v.display_name}


@safe
def get_maintenance_history(
    repos: Repositories, user_id: str, vehicle_id: str, start_date: str | None = None, end_date: str | None = None, limit: int | None = 20
) -> dict:
    recs = repos.history(user_id, vehicle_id, _d(start_date), _d(end_date), max(1, min(int(limit or 20), 50)))
    return {"count": len(recs), "records": [json.loads(r.model_dump_json(exclude={"user_id", "vehicle_id"})) for r in recs]}


@safe
def get_last_service(repos: Repositories, user_id: str, vehicle_id: str, service_type: str) -> dict:
    r = repos.last_service(user_id, vehicle_id, ServiceType(service_type))
    return {"found": bool(r), "record": json.loads(r.model_dump_json(exclude={"user_id", "vehicle_id"})) if r else None}


@safe
def calculate_maintenance_expenses(
    repos: Repositories, user_id: str, vehicle_id: str, start_date: str, end_date: str, all_vehicles: bool | None = False
) -> dict:
    vids = [v.vehicle_id for v in repos.list_vehicles(user_id)] if all_vehicles else [vehicle_id]
    recs = [r for vid in vids for r in repos.history(user_id, vid, limit=50)]
    return expense_summary(recs, date.fromisoformat(start_date), date.fromisoformat(end_date)) | {"vehicles_included": len(vids)}


@safe
def calculate_upcoming_maintenance(
    repos: Repositories,
    user_id: str,
    vehicle_id: str,
    lookahead_miles: int | None = 5000,
    at_miles: int | None = None,
    today: date | None = None,
) -> dict:
    v = repos.get_vehicle(user_id, vehicle_id)
    schedule = load_schedule(v.catalog_id)
    if at_miles is not None:
        return scheduled_at(schedule, max(0, int(at_miles)), v.engine) | {"current_mileage": v.current_mileage}
    recs = repos.history(user_id, vehicle_id, limit=50)
    return upcoming_maintenance(
        schedule,
        v.current_mileage,
        recs,
        repos.open_reminders(user_id, vehicle_id),
        today or date.today(),
        v.engine,
        max(1000, min(int(lookahead_miles or 5000), 30000)),
    )


@safe
def get_vehicle_recalls(make: str, model: str, model_year: int, fetch: Callable[..., dict] = fetch_recalls) -> dict:
    return fetch(make, model, int(model_year))


ACTION_BY_TOOL = {
    "register_vehicle": ActionType.REGISTER_VEHICLE,
    "update_vehicle_mileage": ActionType.UPDATE_MILEAGE,
    "add_maintenance_record": ActionType.ADD_MAINTENANCE_RECORD,
    "create_maintenance_reminder": ActionType.CREATE_REMINDER,
}


@safe
def propose(repos: Repositories, tool_name: str, user_id: str, vehicle_id: str | None, args: dict) -> dict:
    action = ACTION_BY_TOOL[tool_name]
    payload = {k: v for k, v in args.items() if v is not None and k not in ("user_id", "vehicle_id")}
    return propose_action(repos, user_id, None if action == ActionType.REGISTER_VEHICLE else vehicle_id, action, payload)
