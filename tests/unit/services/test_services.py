from __future__ import annotations

import time
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from application.models.domain import ActionType, MaintenanceRecord, ServiceType
from application.services.actions import ActionRejected, execute_action, propose_action
from application.services.calculations import expense_summary, scheduled_at, upcoming_maintenance
from application.services.repositories import VehicleNotFound
from application.services.schedules import load_schedule, service_type_of


def _rec(st, d, miles, cost="75.00", cur="USD", vid="veh-alice-camry"):
    return MaintenanceRecord(
        vehicle_id=vid,
        maintenance_id=f"m-{d}-{st}",
        user_id="user-alice",
        service_type=st,
        service_date=date.fromisoformat(d),
        mileage=miles,
        cost=Decimal(cost),
        currency=cur,
        created_at="2026-01-01T00:00:00+00:00",
    )


# ---------------- schedule (structured, cited) ----------------
def test_camry_schedule_30k_is_the_30k_page():
    s = load_schedule("toyota-camry-2020")
    i30 = next(i for i in s.intervals if i.miles == 30_000)
    assert i30.page == 42 and i30.months == 36
    assert {"Replace cabin air filter", "Replace engine air filter", "Replace engine oil and oil filter", "Rotate tires"} <= set(i30.items)
    assert "Replace spark plugs (2GR-FKS engine only)" not in i30.items  # that's the 60k page — the Phase 2 RAG failure


def test_engine_specific_items_filtered():
    i60 = next(i for i in load_schedule("toyota-camry-2020").intervals if i.miles == 60_000)
    assert any("spark plugs" in x for x in i60.items_for_engine("2GR-FKS"))
    assert not any("spark plugs" in x for x in i60.items_for_engine("A25A-FKS"))


def test_honda_is_condition_based_no_intervals():
    s = load_schedule("honda-civic-2020")
    assert s.schedule_type == "condition_based" and s.intervals == ()


def test_service_type_mapping():
    assert service_type_of("Replace engine oil and oil filter") == ServiceType.OIL_CHANGE
    assert service_type_of("Inspect wiper blades") is None


# ---------------- deterministic calculations ----------------
def test_expenses_decimal_exact_and_currencies_not_mixed():
    recs = [
        _rec(ServiceType.OIL_CHANGE, "2026-02-01", 20_000, "0.10"),
        _rec(ServiceType.OIL_CHANGE, "2026-03-01", 25_000, "0.20"),
        _rec(ServiceType.TIRES, "2026-04-01", 26_000, "400.00", "CAD"),
        _rec(ServiceType.OIL_CHANGE, "2025-12-31", 18_000, "99.00"),
    ]
    out = expense_summary(recs, date(2026, 1, 1), date(2026, 12, 31))
    assert out["totals"] == {"CAD": "400.00", "USD": "0.30"}  # 0.1 + 0.2 == 0.30 exactly (no float error)
    assert out["record_count"] == 3


def test_upcoming_at_29500_points_to_30k_with_citation():
    out = upcoming_maintenance(load_schedule("toyota-camry-2020"), 29_500, [], [], date(2026, 11, 26), engine="A25A-FKS")
    nxt = out["due_soon"][0]
    assert nxt["at_miles"] == 30_000 and nxt["miles_remaining"] == 500
    assert nxt["citation"].endswith("p.42")
    assert "Replace engine air filter" in nxt["items"]


def test_overdue_only_when_no_matching_record():
    s = load_schedule("toyota-camry-2020")
    recs = [_rec(ServiceType.OIL_CHANGE, "2026-06-01", 20_100), _rec(ServiceType.TIRE_ROTATION, "2026-06-01", 25_000)]
    out = upcoming_maintenance(s, 26_000, recs, [], date(2026, 11, 26), engine="A25A-FKS")
    overdue = {o["service_type"] for o in out["possibly_overdue"]}
    assert "oil_change" not in overdue  # done at 20,100 for the 20k milestone
    assert "tire_rotation" not in overdue  # done at 25,000
    assert "cabin_air_filter" in overdue  # 20k milestone, never recorded


def test_upcoming_condition_based_refuses_to_estimate():
    out = upcoming_maintenance(load_schedule("honda-civic-2020"), 41_000, [], [], date(2026, 11, 26))
    assert out["schedule_available"] is False and "Do not estimate intervals" in out["guidance"]


# ---------------- repositories: ownership ----------------
def test_ownership_other_users_vehicle_looks_missing(repos, alice_camry, bob_civic):
    assert repos.get_vehicle("user-alice", "veh-alice-camry").model == "camry"
    with pytest.raises(VehicleNotFound):
        repos.get_vehicle("user-alice", "veh-bob-civic")
    with pytest.raises(VehicleNotFound):
        repos.history("user-alice", "veh-bob-civic")
    assert [v.vehicle_id for v in repos.list_vehicles("user-alice")] == ["veh-alice-camry"]


# ---------------- propose -> execute (ADR-0005) ----------------
def _propose_oil(repos, cost="75.00", miles=30_050):
    return propose_action(
        repos,
        "user-alice",
        "veh-alice-camry",
        ActionType.ADD_MAINTENANCE_RECORD,
        {"service_type": "oil_change", "service_date": "2026-11-20", "mileage": miles, "cost": cost},
    )


def test_propose_writes_only_a_pending_action(repos, alice_camry):
    p = _propose_oil(repos)
    assert p["status"] == "PENDING_CONFIRMATION"
    assert "oil change on 2026-11-20 at 30,050 mi for 75.00 USD" in p["summary"]
    assert repos.history("user-alice", "veh-alice-camry") == []  # nothing written yet


def test_execute_writes_record_bumps_mileage_and_is_idempotent(repos, alice_camry):
    p = _propose_oil(repos)
    r1 = execute_action(repos, "user-alice", p["action_id"])
    assert r1["status"] == "EXECUTED"
    hist = repos.history("user-alice", "veh-alice-camry")
    assert len(hist) == 1 and hist[0].cost == Decimal("75.00")
    assert repos.get_vehicle("user-alice", "veh-alice-camry").current_mileage == 30_050
    assert repos.last_service("user-alice", "veh-alice-camry", ServiceType.OIL_CHANGE).mileage == 30_050
    r2 = execute_action(repos, "user-alice", p["action_id"])  # double click / retry
    assert r2["status"] == "ALREADY_EXECUTED" and len(repos.history("user-alice", "veh-alice-camry")) == 1


def test_execute_by_another_user_is_rejected(repos, alice_camry):
    p = _propose_oil(repos)
    with pytest.raises(ActionRejected):
        execute_action(repos, "user-bob", p["action_id"])


def test_expired_action_is_rejected(repos, alice_camry):
    p = _propose_oil(repos)
    repos.actions.update_item(
        Key={"action_id": p["action_id"]}, UpdateExpression="SET expires_at = :t", ExpressionAttributeValues={":t": int(time.time()) - 1}
    )
    with pytest.raises(ActionRejected, match="expired"):
        execute_action(repos, "user-alice", p["action_id"])


def test_tampered_payload_is_rejected(repos, alice_camry):
    p = _propose_oil(repos, cost="75.00")
    repos.actions.update_item(
        Key={"action_id": p["action_id"]},
        UpdateExpression="SET payload = :p",
        ExpressionAttributeValues={
            ":p": '{"service_type":"oil_change","service_date":"2026-11-20","mileage":30050,"cost":"7500.00","currency":"USD"}'
        },
    )
    with pytest.raises(ActionRejected):
        execute_action(repos, "user-alice", p["action_id"])
    assert repos.history("user-alice", "veh-alice-camry") == []


def test_cannot_propose_for_someone_elses_vehicle(repos, alice_camry, bob_civic):
    with pytest.raises(VehicleNotFound):
        propose_action(repos, "user-alice", "veh-bob-civic", ActionType.UPDATE_MILEAGE, {"new_mileage": 50_000})


def test_mileage_cannot_go_backwards(repos, alice_camry):
    with pytest.raises(ActionRejected, match="lower than"):
        propose_action(repos, "user-alice", "veh-alice-camry", ActionType.UPDATE_MILEAGE, {"new_mileage": 100})


def test_older_record_does_not_lower_mileage(repos, alice_camry):
    p = _propose_oil(repos, miles=20_000)
    execute_action(repos, "user-alice", p["action_id"])
    assert repos.get_vehicle("user-alice", "veh-alice-camry").current_mileage == 29_500


@pytest.mark.parametrize(
    "bad",
    [
        {"service_type": "oil_change", "service_date": "2999-01-01", "mileage": 1, "cost": "1"},  # future date
        {"service_type": "oil_change", "service_date": "2026-01-01", "mileage": -5, "cost": "1"},  # negative mileage
        {"service_type": "oil_change", "service_date": "2026-01-01", "mileage": 5, "cost": "1.234"},  # 3 decimals
        {"service_type": "teleport", "service_date": "2026-01-01", "mileage": 5, "cost": "1"},  # not in vocabulary
        {"service_type": "oil_change", "service_date": "2026-01-01", "mileage": 5, "cost": "1", "user_id": "x"},  # extra field
    ],
)
def test_invalid_inputs_rejected_before_any_write(repos, alice_camry, bad):
    with pytest.raises(ValidationError):
        propose_action(repos, "user-alice", "veh-alice-camry", ActionType.ADD_MAINTENANCE_RECORD, bad)


def test_register_then_reminder_flow(repos):
    p = propose_action(
        repos,
        "user-carol",
        None,
        ActionType.REGISTER_VEHICLE,
        {"make": "Toyota", "model": "Camry", "model_year": 2020, "current_mileage": 12_000},
    )
    vid = execute_action(repos, "user-carol", p["action_id"])["vehicle_id"]
    assert repos.get_vehicle("user-carol", vid).make == "toyota"
    r = propose_action(repos, "user-carol", vid, ActionType.CREATE_REMINDER, {"service_type": "tire_rotation", "due_mileage": 15_000})
    execute_action(repos, "user-carol", r["action_id"])
    assert [x.due_mileage for x in repos.open_reminders("user-carol", vid)] == [15_000]


def test_scheduled_at_exact_and_next_and_beyond():
    s = load_schedule("toyota-camry-2020")
    a = scheduled_at(s, 60_000, engine="2GR-FKS")
    assert a["exact_match"] and a["citation"].endswith("p.46") and any("spark plugs" in x for x in a["items"])
    b = scheduled_at(s, 61_000)
    assert b["at_miles"] == 65_000 and not b["exact_match"]
    assert scheduled_at(s, 500_000)["found"] is False
    assert scheduled_at(load_schedule("honda-civic-2020"), 60_000)["schedule_available"] is False
