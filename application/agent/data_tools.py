"""Local Strands tools (dev mode, AGENT_TOOLS=local): thin wrappers over application/tools/functions.py, the same
logic the Gateway Lambdas run in hosted mode (AGENT_TOOLS=gateway).

Identity: no user_id/vehicle_id parameters here; both come from trusted agent state.
Writes only PROPOSE (pending action, 15 min TTL); a human click executes (ADR-0005).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date

from strands import ToolContext, tool

from application.services.repositories import Repositories
from application.tools import functions as fn

ReposFactory = Callable[[], Repositories]


def _ids(ctx: ToolContext) -> tuple[str, str]:
    st = ctx.agent.state
    return st.get("user_id"), st.get("vehicle_id")


def _out(d: dict) -> str:
    return json.dumps(d, default=str)


def make_data_tools(repos_factory: ReposFactory = Repositories, today: Callable[[], date] = date.today) -> list:
    @tool(context=True)
    def get_vehicle_profile(tool_context: ToolContext) -> str:
        """Get the selected vehicle's profile from the database: make, model, year, engine, current mileage."""
        return _out(fn.get_vehicle_profile(repos_factory(), *_ids(tool_context)))

    @tool(context=True)
    def get_maintenance_history(
        tool_context: ToolContext, start_date: str | None = None, end_date: str | None = None, limit: int = 20
    ) -> str:
        """List recorded maintenance for the selected vehicle, newest first.

        Args:
            start_date: optional ISO date (YYYY-MM-DD) lower bound.
            end_date: optional ISO date upper bound.
            limit: max records (1-50).
        """
        return _out(fn.get_maintenance_history(repos_factory(), *_ids(tool_context), start_date, end_date, limit))

    @tool(context=True)
    def get_last_service(tool_context: ToolContext, service_type: str) -> str:
        """Most recent recorded service of one type for the selected vehicle.

        Args:
            service_type: one of oil_change, tire_rotation, cabin_air_filter, engine_air_filter, spark_plugs,
                engine_coolant, brake_inspection, brake_pads, wiper_blades, fluid_check, battery, tires, inspection, other.
        """
        return _out(fn.get_last_service(repos_factory(), *_ids(tool_context), service_type))

    @tool(context=True)
    def calculate_maintenance_expenses(tool_context: ToolContext, start_date: str, end_date: str, all_vehicles: bool = False) -> str:
        """Exact maintenance spending (computed in code, never estimated) between two ISO dates, inclusive.

        Args:
            start_date: YYYY-MM-DD.
            end_date: YYYY-MM-DD.
            all_vehicles: true = total across all of the user's vehicles; false = selected vehicle only.
        """
        return _out(fn.calculate_maintenance_expenses(repos_factory(), *_ids(tool_context), start_date, end_date, all_vehicles))

    @tool(context=True)
    def calculate_upcoming_maintenance(tool_context: ToolContext, lookahead_miles: int = 5000, at_miles: int | None = None) -> str:
        """Manufacturer-scheduled services (with manual page citations) and tracked items that look overdue.
        Use this, not search_manual, for "what's due at X miles / what's next" questions.

        Args:
            lookahead_miles: how far ahead to list scheduled services (default 5000).
            at_miles: set this when the user asks about a SPECIFIC mileage ("what's due at 60,000 miles?");
                returns exactly that milestone's manufacturer service list.
        """
        return _out(fn.calculate_upcoming_maintenance(repos_factory(), *_ids(tool_context), lookahead_miles, at_miles, today()))

    @tool
    def get_vehicle_recalls(make: str, model: str, model_year: int) -> str:
        """NHTSA recall campaigns for a make, model and model year. Results do NOT confirm that this specific
        vehicle is affected; always tell the user to check their VIN at https://www.nhtsa.gov/recalls.

        Args:
            make: e.g. Toyota.
            model: e.g. Camry.
            model_year: e.g. 2020.
        """
        return _out(fn.get_vehicle_recalls(make, model, model_year))

    def _propose(ctx: ToolContext, name: str, args: dict) -> str:
        user_id, vehicle_id = _ids(ctx)
        return _out(fn.propose(repos_factory(), name, user_id, vehicle_id, args))

    @tool(context=True)
    def add_maintenance_record(
        tool_context: ToolContext,
        service_type: str,
        service_date: str,
        mileage: int,
        cost: str,
        currency: str = "USD",
        service_provider: str | None = None,
        notes: str | None = None,
    ) -> str:
        """PROPOSE recording a completed maintenance service. Saves nothing: the user must confirm in the app.

        Args:
            service_type: one of oil_change, tire_rotation, cabin_air_filter, engine_air_filter, spark_plugs,
                engine_coolant, brake_inspection, brake_pads, wiper_blades, fluid_check, battery, tires, inspection, other.
            service_date: YYYY-MM-DD (not in the future).
            mileage: odometer reading at the service.
            cost: amount as a decimal string, e.g. "75.00".
            currency: ISO 4217 code, default USD.
            service_provider: optional shop name.
            notes: optional short notes.
        """
        return _propose(
            tool_context,
            "add_maintenance_record",
            {
                "service_type": service_type,
                "service_date": service_date,
                "mileage": mileage,
                "cost": cost,
                "currency": currency,
                "service_provider": service_provider,
                "notes": notes,
            },
        )

    @tool(context=True)
    def update_vehicle_mileage(tool_context: ToolContext, new_mileage: int) -> str:
        """PROPOSE updating the selected vehicle's odometer reading (cannot decrease). Saves nothing until confirmed.

        Args:
            new_mileage: the new odometer reading.
        """
        return _propose(tool_context, "update_vehicle_mileage", {"new_mileage": new_mileage})

    @tool(context=True)
    def create_maintenance_reminder(
        tool_context: ToolContext, service_type: str, due_date: str | None = None, due_mileage: int | None = None, note: str | None = None
    ) -> str:
        """PROPOSE a reminder for the selected vehicle (by date and/or mileage). Saves nothing until confirmed.

        Args:
            service_type: one of oil_change, tire_rotation, cabin_air_filter, engine_air_filter, spark_plugs,
                engine_coolant, brake_inspection, brake_pads, wiper_blades, fluid_check, battery, tires, inspection, other.
            due_date: optional YYYY-MM-DD.
            due_mileage: optional odometer reading.
            note: optional short note.
        """
        return _propose(
            tool_context,
            "create_maintenance_reminder",
            {"service_type": service_type, "due_date": due_date, "due_mileage": due_mileage, "note": note},
        )

    @tool(context=True)
    def register_vehicle(
        tool_context: ToolContext,
        make: str,
        model: str,
        model_year: int,
        current_mileage: int,
        trim: str | None = None,
        engine: str | None = None,
    ) -> str:
        """PROPOSE registering a new vehicle for the user. Saves nothing until confirmed.

        Args:
            make: e.g. Toyota.
            model: e.g. Camry.
            model_year: e.g. 2020.
            current_mileage: current odometer reading.
            trim: optional trim.
            engine: optional engine code, e.g. A25A-FKS.
        """
        return _propose(
            tool_context,
            "register_vehicle",
            {"make": make, "model": model, "model_year": model_year, "current_mileage": current_mileage, "trim": trim, "engine": engine},
        )

    return [
        get_vehicle_profile,
        get_maintenance_history,
        get_last_service,
        calculate_maintenance_expenses,
        calculate_upcoming_maintenance,
        get_vehicle_recalls,
        add_maintenance_record,
        update_vehicle_mileage,
        create_maintenance_reminder,
        register_vehicle,
    ]
