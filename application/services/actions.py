"""Write confirmation (ADR-0005): the model can only PROPOSE; a human click EXECUTES.

propose_action()  — called by write tools. Validates input, checks ownership, stores a PendingAction (15 min TTL).
                    Writes nothing else. (Phase 5: runs in the write-proposals Lambda: PutItem on pending-actions only.)
execute_action()  — called by the application server after the user clicks Confirm, never by the model.
                    One TransactWriteItems: consume the action (PENDING -> EXECUTED, same user, not expired,
                    same payload hash) + apply the change with conditional writes. Retries/double clicks are no-ops.
                    (Phase 5: runs in the action-executor Lambda.)
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import UTC, datetime

from botocore.exceptions import ClientError

from application.models.domain import (
    ACTION_INPUTS,
    ActionStatus,
    ActionType,
    AddMaintenanceRecordInput,
    CreateReminderInput,
    MaintenanceRecord,
    RegisterVehicleInput,
    Reminder,
    UpdateMileageInput,
    Vehicle,
)
from application.services.repositories import Repositories, VehicleNotFound, to_item

ACTION_TTL_SECONDS = 15 * 60


class ActionRejected(Exception):
    """Execution refused: not pending, wrong user, expired, tampered, or a business rule failed."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _hash(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def _summary(action_type: ActionType, p: dict, vehicle: Vehicle | None) -> str:
    v = vehicle.display_name if vehicle else f"{p.get('model_year')} {str(p.get('make', '')).title()} {str(p.get('model', '')).title()}"
    if action_type == ActionType.ADD_MAINTENANCE_RECORD:
        return (
            f"Record {p['service_type'].replace('_', ' ')} on {p['service_date']} at {p['mileage']:,} mi "
            f"for {p['cost']} {p['currency']} ({v})"
        )
    if action_type == ActionType.UPDATE_MILEAGE:
        return f"Update mileage of {v} from {vehicle.current_mileage:,} to {p['new_mileage']:,} mi"
    if action_type == ActionType.CREATE_REMINDER:
        due = " and ".join(
            x for x in [p.get("due_date") and f"on {p['due_date']}", p.get("due_mileage") and f"at {p['due_mileage']:,} mi"] if x
        )
        return f"Remind about {p['service_type'].replace('_', ' ')} {due} ({v})"
    return f"Register vehicle {v} with {p['current_mileage']:,} {p['mileage_unit']}"


def propose_action(repos: Repositories, user_id: str, vehicle_id: str | None, action_type: ActionType, raw_input: dict) -> dict:
    inp = ACTION_INPUTS[action_type].model_validate(raw_input)  # raises pydantic.ValidationError on bad input
    vehicle = None
    if action_type != ActionType.REGISTER_VEHICLE:
        vehicle = repos.get_vehicle(user_id, vehicle_id)  # ownership check before anything is stored
        if action_type == ActionType.UPDATE_MILEAGE and inp.new_mileage < vehicle.current_mileage:
            raise ActionRejected(f"new mileage {inp.new_mileage:,} is lower than the recorded {vehicle.current_mileage:,}")
    payload = json.loads(inp.model_dump_json())
    action_id = f"act-{uuid.uuid4().hex}"
    item = {
        "action_id": action_id,
        "user_id": user_id,
        "vehicle_id": vehicle_id or "",
        "action_type": action_type.value,
        "payload": json.dumps(payload),
        "payload_hash": _hash(payload),
        "summary": _summary(action_type, payload, vehicle),
        "status": ActionStatus.PENDING.value,
        "created_at": _now(),
        "expires_at": int(time.time()) + ACTION_TTL_SECONDS,
    }
    repos.actions.put_item(Item=item, ConditionExpression="attribute_not_exists(action_id)")
    return {
        "status": "PENDING_CONFIRMATION",
        "action_id": action_id,
        "summary": item["summary"],
        "expires_in_seconds": ACTION_TTL_SECONDS,
        "message": "Nothing has been saved yet. The user must confirm this in the app.",
    }


def execute_action(repos: Repositories, user_id: str, action_id: str) -> dict:
    act = repos.actions.get_item(Key={"action_id": action_id}, ConsistentRead=True).get("Item")
    if not act or act["user_id"] != user_id:
        raise ActionRejected("unknown action")  # same message for not-found and not-yours
    if act["status"] == ActionStatus.EXECUTED.value:
        return {"status": "ALREADY_EXECUTED", "action_id": action_id, "summary": act["summary"]}
    payload = json.loads(act["payload"])
    action_type = ActionType(act["action_type"])
    now_epoch = int(time.time())
    client = repos.db.meta.client
    consume = {
        "Update": {
            "TableName": repos.names["actions"],
            "Key": _ser(client, {"action_id": action_id}),
            "UpdateExpression": "SET #s = :executed, executed_at = :now",
            "ConditionExpression": "#s = :pending AND user_id = :u AND expires_at > :t AND payload_hash = :h",
            "ExpressionAttributeNames": {"#s": "status"},
            "ExpressionAttributeValues": _ser(
                client,
                {
                    ":executed": ActionStatus.EXECUTED.value,
                    ":pending": ActionStatus.PENDING.value,
                    ":now": _now(),
                    ":u": user_id,
                    ":t": now_epoch,
                    ":h": _hash(payload),
                },
            ),
        }
    }
    ops, result = _apply_ops(repos, user_id, act["vehicle_id"], action_id, action_type, payload)
    try:
        repos.db.meta.client.transact_write_items(TransactItems=[consume, *ops])
    except ClientError as e:
        if e.response["Error"]["Code"] == "TransactionCanceledException":
            reasons = [r.get("Code") for r in e.response.get("CancellationReasons", [])]
            if reasons and reasons[0] == "ConditionalCheckFailed":
                raise ActionRejected("action is expired, already used, or was modified") from e
            raise ActionRejected(f"change rejected by a data rule: {reasons}") from e
        raise
    return {"status": "EXECUTED", "action_id": action_id, "summary": act["summary"], **result}


def _apply_ops(
    repos: Repositories, user_id: str, vehicle_id: str, action_id: str, action_type: ActionType, payload: dict
) -> tuple[list[dict], dict]:
    """DynamoDB TransactWrite items for each action type. IDs derive from action_id => idempotent."""
    client_v = repos.db.meta.client
    t = repos.names
    suffix = action_id.removeprefix("act-")[:20]
    if action_type == ActionType.REGISTER_VEHICLE:
        inp = RegisterVehicleInput.model_validate(payload)
        new_id = f"veh-{suffix}"
        v = Vehicle(user_id=user_id, vehicle_id=new_id, created_at=_now(), updated_at=_now(), **inp.model_dump())
        return (
            [
                {
                    "Put": {
                        "TableName": t["vehicles"],
                        "Item": _ser(client_v, to_item(v)),
                        "ConditionExpression": "attribute_not_exists(vehicle_id)",
                    }
                }
            ],
            {"vehicle_id": new_id},
        )
    if action_type == ActionType.UPDATE_MILEAGE:
        inp = UpdateMileageInput.model_validate(payload)
        return ([_mileage_update(client_v, t, user_id, vehicle_id, inp.new_mileage)], {"new_mileage": inp.new_mileage})
    if action_type == ActionType.ADD_MAINTENANCE_RECORD:
        inp = AddMaintenanceRecordInput.model_validate(payload)
        mid = f"mnt-{suffix}"
        rec = MaintenanceRecord(
            vehicle_id=vehicle_id, maintenance_id=mid, user_id=user_id, created_at=_now(), source_action_id=action_id, **inp.model_dump()
        )
        item = to_item(rec) | {
            "record_sk": f"{rec.service_date.isoformat()}#{mid}",
            "vehicle_service": f"{vehicle_id}#{rec.service_type.value}",
        }
        ops = [{"Put": {"TableName": t["records"], "Item": _ser(client_v, item), "ConditionExpression": "attribute_not_exists(record_sk)"}}]
        # the vehicle must exist for this user; bump mileage only if the record is newer (odometer never decreases)
        vehicle = repos.get_vehicle(user_id, vehicle_id)
        if inp.mileage > vehicle.current_mileage:
            ops.append(_mileage_update(client_v, t, user_id, vehicle_id, inp.mileage))
        else:
            ops.append(
                {
                    "ConditionCheck": {
                        "TableName": t["vehicles"],
                        "Key": _ser(client_v, {"user_id": user_id, "vehicle_id": vehicle_id}),
                        "ConditionExpression": "attribute_exists(vehicle_id)",
                    }
                }
            )
        return ops, {"maintenance_id": mid}
    if action_type == ActionType.CREATE_REMINDER:
        inp = CreateReminderInput.model_validate(payload)
        rid = f"rem-{suffix}"
        rem = Reminder(vehicle_id=vehicle_id, reminder_id=rid, user_id=user_id, created_at=_now(), **inp.model_dump())
        # sparse GSI key: present only while OPEN; mileage-only reminders sort last
        item = to_item(rem) | {"open_due_date": rem.due_date.isoformat() if rem.due_date else "9999-12-31"}
        return (
            [
                {
                    "Put": {
                        "TableName": t["reminders"],
                        "Item": _ser(client_v, item),
                        "ConditionExpression": "attribute_not_exists(reminder_id)",
                    }
                },
                {
                    "ConditionCheck": {
                        "TableName": t["vehicles"],
                        "Key": _ser(client_v, {"user_id": user_id, "vehicle_id": vehicle_id}),
                        "ConditionExpression": "attribute_exists(vehicle_id)",
                    }
                },
            ],
            {"reminder_id": rid},
        )
    raise ActionRejected(f"unsupported action {action_type}")


def _mileage_update(client, t: dict, user_id: str, vehicle_id: str, new_mileage: int) -> dict:
    return {
        "Update": {
            "TableName": t["vehicles"],
            "Key": _ser(client, {"user_id": user_id, "vehicle_id": vehicle_id}),
            "UpdateExpression": "SET current_mileage = :m, updated_at = :now",
            "ConditionExpression": "attribute_exists(vehicle_id) AND current_mileage <= :m",
            "ExpressionAttributeValues": _ser(client, {":m": new_mileage, ":now": _now()}),
        }
    }


def _ser(client, d: dict) -> dict:
    """Identity on purpose. `repos.db.meta.client` belongs to a boto3 *resource*, which registers handlers that
    serialise plain Python values to DynamoDB AttributeValues automatically. Pre-serialising ({"S": ...}) would
    double-wrap every value into a map (found by the moto tests, 2026-11-27). Keep values plain."""
    return d


__all__ = ["ActionRejected", "VehicleNotFound", "execute_action", "propose_action"]
