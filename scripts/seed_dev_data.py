#!/usr/bin/env python3
"""Seed dev DynamoDB with two test users (synthetic data). Idempotent: existing items are left untouched.

  python scripts/seed_dev_data.py --dry-run
  python scripts/seed_dev_data.py           # writes ~11 small items (< $0.0001)

Alice: 2020 Camry (A25A-FKS) at 29,500 mi, history with a deliberately missing cabin-air-filter change
       (so 'possibly overdue' is demonstrable) and an open tire-rotation reminder.
Bob:   2020 Civic at 41,000 mi (Maintenance Minder; used for cross-user isolation tests).
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from botocore.exceptions import ClientError

from application.models.domain import MaintenanceRecord, Reminder, ServiceType, Vehicle
from application.services.repositories import Repositories, to_item

NOW = datetime.now(UTC).isoformat(timespec="seconds")

VEHICLES = [
    Vehicle(
        user_id="user-alice",
        vehicle_id="veh-alice-camry",
        make="toyota",
        model="camry",
        model_year=2020,
        trim="LE",
        engine="A25A-FKS",
        current_mileage=29_500,
        created_at=NOW,
        updated_at=NOW,
    ),
    Vehicle(
        user_id="user-bob",
        vehicle_id="veh-bob-civic",
        make="honda",
        model="civic",
        model_year=2020,
        trim="EX",
        current_mileage=41_000,
        created_at=NOW,
        updated_at=NOW,
    ),
]


def _r(vid, uid, n, st, d, miles, cost, provider):
    return MaintenanceRecord(
        vehicle_id=vid,
        maintenance_id=f"mnt-seed-{n:03d}",
        user_id=uid,
        service_type=st,
        service_date=date.fromisoformat(d),
        mileage=miles,
        cost=Decimal(cost),
        currency="USD",
        service_provider=provider,
        notes="seed data",
        created_at=NOW,
    )


A, B = ("veh-alice-camry", "user-alice"), ("veh-bob-civic", "user-bob")
RECORDS = [
    _r(*A, 1, ServiceType.OIL_CHANGE, "2025-01-15", 10_050, "64.99", "Springfield Toyota"),
    _r(*A, 2, ServiceType.TIRE_ROTATION, "2025-01-15", 10_050, "0.00", "Springfield Toyota"),
    _r(*A, 3, ServiceType.OIL_CHANGE, "2025-07-10", 20_100, "68.50", "Springfield Toyota"),
    _r(*A, 4, ServiceType.TIRE_ROTATION, "2026-03-02", 25_000, "25.00", "QuickLube Main St"),
    _r(*A, 5, ServiceType.BRAKE_INSPECTION, "2026-03-02", 25_000, "0.00", "QuickLube Main St"),
    _r(*A, 6, ServiceType.BATTERY, "2026-09-14", 28_900, "189.00", "AutoParts Plus"),
    _r(*B, 7, ServiceType.OIL_CHANGE, "2026-04-02", 38_000, "59.00", "Honda of Riverside"),
    _r(*B, 8, ServiceType.TIRES, "2026-08-20", 40_200, "612.40", "TireWorld"),
]
REMINDERS = [
    Reminder(
        vehicle_id="veh-alice-camry",
        reminder_id="rem-seed-001",
        user_id="user-alice",
        service_type=ServiceType.TIRE_ROTATION,
        due_mileage=30_000,
        note="seed reminder",
        created_at=NOW,
    ),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    items = (
        [("vehicles", to_item(v), "vehicle_id") for v in VEHICLES]
        + [
            (
                "records",
                to_item(r)
                | {
                    "record_sk": f"{r.service_date.isoformat()}#{r.maintenance_id}",
                    "vehicle_service": f"{r.vehicle_id}#{r.service_type.value}",
                },
                "record_sk",
            )
            for r in RECORDS
        ]
        + [
            ("reminders", to_item(r) | {"open_due_date": r.due_date.isoformat() if r.due_date else "9999-12-31"}, "reminder_id")
            for r in REMINDERS
        ]
    )
    if args.dry_run:
        for table, item, _ in items:
            print(
                f"{table:9s} {item.get('vehicle_id')} {item.get('service_type', '')} {item.get('mileage', item.get('current_mileage', ''))}"
            )
        print(f"DRY RUN: {len(items)} items, no AWS calls.")
        return 0
    repos = Repositories()
    tables = {"vehicles": repos.vehicles, "records": repos.records, "reminders": repos.reminders}
    written = skipped = 0
    for table, item, key_attr in items:
        try:
            tables[table].put_item(Item=item, ConditionExpression=f"attribute_not_exists({key_attr})")
            written += 1
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            skipped += 1
    print(f"seeded: {written} written, {skipped} already present")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
