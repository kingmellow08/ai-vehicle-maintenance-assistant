"""Vehicle lookup for the agent: DynamoDB GetItem on (user_id, vehicle_id) == the ownership check (Phase 4)."""

from __future__ import annotations

from application.models.domain import Vehicle as DbVehicle
from application.rag.corpus import Vehicle as CorpusVehicle
from application.services.repositories import Repositories, VehicleNotFound

__all__ = ["VehicleNotFound", "corpus_vehicle", "get_vehicle"]


def get_vehicle(user_id: str, vehicle_id: str, repos: Repositories | None = None) -> DbVehicle:
    """Raises VehicleNotFound if the vehicle doesn't exist or isn't owned by user_id."""
    return (repos or Repositories()).get_vehicle(user_id, vehicle_id)


def corpus_vehicle(v: DbVehicle) -> CorpusVehicle:
    """The make/model/year view used by the KB metadata filter (only real manuals: is_synthetic=False)."""
    return CorpusVehicle(vehicle_id=v.vehicle_id, make=v.make, model=v.model, model_year=v.model_year, market="us", is_synthetic=False)
