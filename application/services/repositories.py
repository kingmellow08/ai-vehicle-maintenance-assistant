"""DynamoDB access for the four tables (access patterns AP1–AP13, docs/architecture/phase-0-architecture.md §6).

Ownership rule: every vehicle-scoped read starts with GetItem(vehicles, {user_id, vehicle_id}). A vehicle that
exists but belongs to someone else is indistinguishable from one that doesn't exist (no ID enumeration).
"""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from botocore.config import Config

from application.models.domain import MaintenanceRecord, Reminder, ReminderStatus, ServiceType, Vehicle

_CFG = Config(connect_timeout=3, read_timeout=10, retries={"mode": "standard", "max_attempts": 3})


class VehicleNotFound(LookupError):
    """Vehicle doesn't exist OR isn't owned by the caller (deliberately the same error)."""


def table_names() -> dict[str, str]:
    return {
        "vehicles": os.getenv("VEHICLES_TABLE", "avma-dev-vehicles"),
        "records": os.getenv("MAINTENANCE_RECORDS_TABLE", "avma-dev-maintenance-records"),
        "reminders": os.getenv("REMINDERS_TABLE", "avma-dev-reminders"),
        "actions": os.getenv("PENDING_ACTIONS_TABLE", "avma-dev-pending-actions"),
    }


def _resource():
    return boto3.resource("dynamodb", region_name=os.getenv("AWS_REGION", "us-east-1"), config=_CFG)


def to_item(model) -> dict:
    """Pydantic model -> DynamoDB item (dates as ISO strings, money as Decimal, drop None)."""
    out = {}
    for k, v in model.model_dump(mode="python").items():
        if v is None:
            continue
        if isinstance(v, date):
            v = v.isoformat()
        elif isinstance(v, float):
            v = Decimal(str(v))
        elif hasattr(v, "value"):
            v = v.value
        out[k] = v
    return out


def _from_item(cls, item: dict):
    """DynamoDB item -> model. DynamoDB numbers come back as Decimal and drop trailing zeros (75.00 -> 75):
    integers become int, money is re-quantised to cents."""
    out = {}
    for k, v in item.items():
        if k not in cls.model_fields:
            continue
        if isinstance(v, Decimal):
            v = v.quantize(Decimal("0.01")) if k == "cost" else (int(v) if v == v.to_integral_value() else v)
        out[k] = v
    return cls.model_validate(out)


class Repositories:
    """All data access for one request. Construct with a boto3 resource (tests pass a moto-backed one)."""

    def __init__(self, dynamodb=None, names: dict[str, str] | None = None):
        self.db = dynamodb or _resource()
        n = names or table_names()
        self.names = n
        self.vehicles = self.db.Table(n["vehicles"])
        self.records = self.db.Table(n["records"])
        self.reminders = self.db.Table(n["reminders"])
        self.actions = self.db.Table(n["actions"])

    # ---- vehicles (AP1, AP2) ----
    def get_vehicle(self, user_id: str, vehicle_id: str) -> Vehicle:
        item = self.vehicles.get_item(Key={"user_id": user_id, "vehicle_id": vehicle_id}, ConsistentRead=True).get("Item")
        if not item:
            raise VehicleNotFound(vehicle_id)
        return _from_item(Vehicle, item)

    def list_vehicles(self, user_id: str) -> list[Vehicle]:
        resp = self.vehicles.query(KeyConditionExpression=Key("user_id").eq(user_id))
        return [_from_item(Vehicle, i) for i in resp["Items"]]

    # ---- maintenance records (AP6, AP7, AP8) ----
    def history(
        self, user_id: str, vehicle_id: str, start: date | None = None, end: date | None = None, limit: int = 50
    ) -> list[MaintenanceRecord]:
        self.get_vehicle(user_id, vehicle_id)  # ownership check
        cond = Key("vehicle_id").eq(vehicle_id)
        if start or end:
            lo = (start or date(1900, 1, 1)).isoformat()
            hi = (end or date(2999, 12, 31)).isoformat() + "#~"  # '~' sorts after any maintenance_id
            cond = cond & Key("record_sk").between(lo, hi)
        items, kwargs = [], {"KeyConditionExpression": cond, "ScanIndexForward": False}
        while len(items) < limit:
            resp = self.records.query(**kwargs, Limit=limit - len(items))
            items += resp["Items"]
            if "LastEvaluatedKey" not in resp:
                break
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
        return [_from_item(MaintenanceRecord, i) for i in items]

    def last_service(self, user_id: str, vehicle_id: str, service_type: ServiceType) -> MaintenanceRecord | None:
        self.get_vehicle(user_id, vehicle_id)
        resp = self.records.query(
            IndexName="by-service-type",
            KeyConditionExpression=Key("vehicle_service").eq(f"{vehicle_id}#{service_type.value}"),
            ScanIndexForward=False,
            Limit=1,
        )
        return _from_item(MaintenanceRecord, resp["Items"][0]) if resp["Items"] else None

    # ---- reminders (AP10) ----
    def open_reminders(self, user_id: str, vehicle_id: str) -> list[Reminder]:
        self.get_vehicle(user_id, vehicle_id)
        resp = self.reminders.query(IndexName="open-by-due-date", KeyConditionExpression=Key("vehicle_id").eq(vehicle_id))
        return [_from_item(Reminder, i) for i in resp["Items"] if i.get("status") == ReminderStatus.OPEN.value]
