"""Domain models: the single source of truth for entities and tool inputs/outputs (Pydantic v2).

Money is Decimal with an ISO-4217 currency. Dates are ISO dates. Mileage is an int in `mileage_unit`.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

ID = r"^[a-z0-9][a-z0-9-]{2,62}$"
MAX_MILEAGE = 1_000_000


class ServiceType(StrEnum):
    """Controlled vocabulary: normalised before storage so GSI keys (vehicle#service_type) are consistent."""

    OIL_CHANGE = "oil_change"
    TIRE_ROTATION = "tire_rotation"
    CABIN_AIR_FILTER = "cabin_air_filter"
    ENGINE_AIR_FILTER = "engine_air_filter"
    SPARK_PLUGS = "spark_plugs"
    ENGINE_COOLANT = "engine_coolant"
    BRAKE_INSPECTION = "brake_inspection"
    BRAKE_PADS = "brake_pads"
    WIPER_BLADES = "wiper_blades"
    FLUID_CHECK = "fluid_check"
    BATTERY = "battery"
    TIRES = "tires"
    INSPECTION = "inspection"
    OTHER = "other"


class ActionType(StrEnum):
    REGISTER_VEHICLE = "register_vehicle"
    UPDATE_MILEAGE = "update_vehicle_mileage"
    ADD_MAINTENANCE_RECORD = "add_maintenance_record"
    CREATE_REMINDER = "create_maintenance_reminder"


class ActionStatus(StrEnum):
    PENDING = "PENDING"
    EXECUTED = "EXECUTED"


class ReminderStatus(StrEnum):
    OPEN = "OPEN"
    DONE = "DONE"
    DISMISSED = "DISMISSED"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def _not_future(v: date) -> date:
    if v > date.today():
        raise ValueError("date cannot be in the future")
    return v


# ---------- entities ----------
class Vehicle(_Strict):
    user_id: str = Field(pattern=ID)
    vehicle_id: str = Field(pattern=ID)
    make: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=40)
    model_year: int = Field(ge=1980, le=2100)
    trim: str | None = Field(default=None, max_length=60)
    engine: str | None = Field(default=None, max_length=40)
    current_mileage: int = Field(ge=0, le=MAX_MILEAGE)
    mileage_unit: str = Field(default="mi", pattern="^(mi|km)$")
    created_at: str
    updated_at: str

    @property
    def catalog_id(self) -> str:
        """Key into data/metadata (schedules, manuals): make-model-year."""
        return f"{self.make}-{self.model}-{self.model_year}".lower().replace(" ", "-")

    @property
    def display_name(self) -> str:
        return f"{self.model_year} {self.make.title()} {self.model.title()}"


class MaintenanceRecord(_Strict):
    vehicle_id: str
    maintenance_id: str
    user_id: str
    service_type: ServiceType
    service_date: date
    mileage: int = Field(ge=0, le=MAX_MILEAGE)
    cost: Decimal = Field(ge=0, le=Decimal("100000"), decimal_places=2)
    currency: str = Field(pattern="^[A-Z]{3}$")
    service_provider: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)
    created_at: str
    source_action_id: str | None = None


class Reminder(_Strict):
    vehicle_id: str
    reminder_id: str
    user_id: str
    service_type: ServiceType
    due_date: date | None = None
    due_mileage: int | None = Field(default=None, ge=0, le=MAX_MILEAGE)
    status: ReminderStatus = ReminderStatus.OPEN
    note: str | None = Field(default=None, max_length=200)
    created_at: str


# ---------- tool inputs (validated before anything touches DynamoDB) ----------
class RegisterVehicleInput(_Strict):
    make: str = Field(min_length=1, max_length=40)
    model: str = Field(min_length=1, max_length=40)
    model_year: int = Field(ge=1980, le=2100)
    trim: str | None = Field(default=None, max_length=60)
    engine: str | None = Field(default=None, max_length=40)
    current_mileage: int = Field(ge=0, le=MAX_MILEAGE)
    mileage_unit: str = Field(default="mi", pattern="^(mi|km)$")

    @field_validator("make", "model")
    @classmethod
    def _lower(cls, v: str) -> str:
        return " ".join(v.lower().split())


class UpdateMileageInput(_Strict):
    new_mileage: int = Field(ge=0, le=MAX_MILEAGE)


class AddMaintenanceRecordInput(_Strict):
    service_type: ServiceType
    service_date: date
    mileage: int = Field(ge=0, le=MAX_MILEAGE)
    cost: Decimal = Field(ge=0, le=Decimal("100000"), decimal_places=2)
    currency: str = Field(default="USD", pattern="^[A-Z]{3}$")
    service_provider: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)

    _date = field_validator("service_date")(_not_future)


class CreateReminderInput(_Strict):
    service_type: ServiceType
    due_date: date | None = None
    due_mileage: int | None = Field(default=None, ge=0, le=MAX_MILEAGE)
    note: str | None = Field(default=None, max_length=200)

    def model_post_init(self, _ctx) -> None:
        if self.due_date is None and self.due_mileage is None:
            raise ValueError("a reminder needs due_date or due_mileage")


ACTION_INPUTS: dict[ActionType, type[_Strict]] = {
    ActionType.REGISTER_VEHICLE: RegisterVehicleInput,
    ActionType.UPDATE_MILEAGE: UpdateMileageInput,
    ActionType.ADD_MAINTENANCE_RECORD: AddMaintenanceRecordInput,
    ActionType.CREATE_REMINDER: CreateReminderInput,
}
