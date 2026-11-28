"""moto-backed DynamoDB with the same keys/GSIs/TTL as infrastructure/environments/dev/main.tf (dynamodb_tables)."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import boto3
import pytest
from moto import mock_aws

from application.services.repositories import Repositories, to_item

NAMES = {"vehicles": "t-vehicles", "records": "t-records", "reminders": "t-reminders", "actions": "t-actions"}


def _create_tables(db) -> None:
    db.create_table(
        TableName=NAMES["vehicles"],
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "vehicle_id", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "vehicle_id", "AttributeType": "S"}],
    )
    db.create_table(
        TableName=NAMES["records"],
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "vehicle_id", "KeyType": "HASH"}, {"AttributeName": "record_sk", "KeyType": "RANGE"}],
        AttributeDefinitions=[
            {"AttributeName": a, "AttributeType": "S"} for a in ("vehicle_id", "record_sk", "vehicle_service", "service_date")
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "by-service-type",
                "Projection": {"ProjectionType": "ALL"},
                "KeySchema": [
                    {"AttributeName": "vehicle_service", "KeyType": "HASH"},
                    {"AttributeName": "service_date", "KeyType": "RANGE"},
                ],
            }
        ],
    )
    db.create_table(
        TableName=NAMES["reminders"],
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "vehicle_id", "KeyType": "HASH"}, {"AttributeName": "reminder_id", "KeyType": "RANGE"}],
        AttributeDefinitions=[{"AttributeName": a, "AttributeType": "S"} for a in ("vehicle_id", "reminder_id", "open_due_date")],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "open-by-due-date",
                "Projection": {"ProjectionType": "ALL"},
                "KeySchema": [{"AttributeName": "vehicle_id", "KeyType": "HASH"}, {"AttributeName": "open_due_date", "KeyType": "RANGE"}],
            }
        ],
    )
    db.create_table(
        TableName=NAMES["actions"],
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "action_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "action_id", "AttributeType": "S"}],
    )


@pytest.fixture
def repos():
    os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
    for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        os.environ[k] = "testing"  # never touch a real account from unit tests
    os.environ.pop("AWS_PROFILE", None)
    with mock_aws():
        db = boto3.resource("dynamodb", region_name="us-east-1")
        _create_tables(db)
        yield Repositories(dynamodb=db, names=NAMES)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@pytest.fixture
def alice_camry(repos):
    from application.models.domain import Vehicle

    v = Vehicle(
        user_id="user-alice",
        vehicle_id="veh-alice-camry",
        make="toyota",
        model="camry",
        model_year=2020,
        engine="A25A-FKS",
        current_mileage=29_500,
        created_at=now(),
        updated_at=now(),
    )
    repos.vehicles.put_item(Item=to_item(v))
    return v


@pytest.fixture
def bob_civic(repos):
    from application.models.domain import Vehicle

    v = Vehicle(
        user_id="user-bob",
        vehicle_id="veh-bob-civic",
        make="honda",
        model="civic",
        model_year=2020,
        current_mileage=41_000,
        created_at=now(),
        updated_at=now(),
    )
    repos.vehicles.put_item(Item=to_item(v))
    return v
