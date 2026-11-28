"""Single source of truth for the Gateway (MCP) tools: names, targets, descriptions, parameters.

Used by: Lambda dispatch (application/tools/handlers.py), Terraform tool schemas
(scripts/generate_tool_schemas.py -> infrastructure/environments/dev/tool_schemas.json) and tests (sync check).

Identity parameters (user_id, vehicle_id) ARE part of the Gateway schemas because the Lambda needs them, but the
agent's TrustedIdentityHook overwrites them with trusted values on every call (ADR-0006), and Lambdas re-check
ownership in DynamoDB. Only the Runtime role can call the Gateway (AWS_IAM authorizer, ADR-0007).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from application.models.domain import ServiceType

SERVICE_TYPES = ", ".join(s.value for s in ServiceType)
IDENTITY_NOTE = "Set automatically by the application; any value you provide is replaced."


@dataclass(frozen=True)
class Param:
    name: str
    type: str  # string | integer | number | boolean
    description: str
    required: bool = False


@dataclass(frozen=True)
class ToolDef:
    name: str
    target: str  # read-tools | write-proposals | recalls
    description: str
    params: tuple[Param, ...] = field(default_factory=tuple)


USER = Param("user_id", "string", f"Owner of the data. {IDENTITY_NOTE}", True)
VEHICLE = Param("vehicle_id", "string", f"Selected vehicle. {IDENTITY_NOTE}", True)
ST = Param("service_type", "string", f"One of: {SERVICE_TYPES}.", True)

TOOLS: tuple[ToolDef, ...] = (
    ToolDef(
        "get_vehicle_profile",
        "read-tools",
        "Get the selected vehicle's profile from the database: make, model, year, engine, current mileage.",
        (USER, VEHICLE),
    ),
    ToolDef(
        "get_maintenance_history",
        "read-tools",
        "List recorded maintenance for the selected vehicle, newest first.",
        (
            USER,
            VEHICLE,
            Param("start_date", "string", "Optional ISO date lower bound (YYYY-MM-DD)."),
            Param("end_date", "string", "Optional ISO date upper bound."),
            Param("limit", "integer", "Max records, 1-50."),
        ),
    ),
    ToolDef("get_last_service", "read-tools", "Most recent recorded service of one type for the selected vehicle.", (USER, VEHICLE, ST)),
    ToolDef(
        "calculate_maintenance_expenses",
        "read-tools",
        "Exact maintenance spending between two ISO dates (inclusive), computed in code. Never estimate spending yourself.",
        (
            USER,
            VEHICLE,
            Param("start_date", "string", "YYYY-MM-DD.", True),
            Param("end_date", "string", "YYYY-MM-DD.", True),
            Param("all_vehicles", "boolean", "true = across all the user's vehicles; false = selected vehicle only."),
        ),
    ),
    ToolDef(
        "calculate_upcoming_maintenance",
        "read-tools",
        "Manufacturer-scheduled services with manual page citations. Use for 'what is due at X miles' (set at_miles) "
        "and 'what should I do next'. Never derive intervals from search results or memory.",
        (
            USER,
            VEHICLE,
            Param("lookahead_miles", "integer", "How far ahead to list scheduled services (default 5000)."),
            Param("at_miles", "integer", "Set when the user asks about a specific mileage; returns that milestone's list."),
        ),
    ),
    ToolDef(
        "get_vehicle_recalls",
        "recalls",
        "NHTSA recall campaigns for a make, model and model year. Results do NOT confirm that this specific vehicle is "
        "affected; always tell the user to check their VIN at https://www.nhtsa.gov/recalls.",
        (
            Param("make", "string", "Vehicle make, e.g. Toyota.", True),
            Param("model", "string", "Vehicle model, e.g. Camry.", True),
            Param("model_year", "integer", "Model year, e.g. 2020.", True),
        ),
    ),
    ToolDef(
        "register_vehicle",
        "write-proposals",
        "PROPOSE registering a new vehicle. Saves nothing: the user must confirm in the app.",
        (
            USER,
            Param("make", "string", "e.g. Toyota.", True),
            Param("model", "string", "e.g. Camry.", True),
            Param("model_year", "integer", "e.g. 2020.", True),
            Param("current_mileage", "integer", "Odometer reading.", True),
            Param("trim", "string", "Optional trim."),
            Param("engine", "string", "Optional engine code, e.g. A25A-FKS."),
        ),
    ),
    ToolDef(
        "update_vehicle_mileage",
        "write-proposals",
        "PROPOSE updating the selected vehicle's odometer reading (cannot decrease). Saves nothing until confirmed.",
        (USER, VEHICLE, Param("new_mileage", "integer", "New odometer reading.", True)),
    ),
    ToolDef(
        "add_maintenance_record",
        "write-proposals",
        "PROPOSE recording a completed maintenance service. Saves nothing: the user must confirm in the app.",
        (
            USER,
            VEHICLE,
            ST,
            Param("service_date", "string", "YYYY-MM-DD, not in the future.", True),
            Param("mileage", "integer", "Odometer reading at the service.", True),
            Param("cost", "string", 'Amount as a decimal string, e.g. "75.00".', True),
            Param("currency", "string", "ISO 4217 code, default USD."),
            Param("service_provider", "string", "Optional shop name."),
            Param("notes", "string", "Optional short notes."),
        ),
    ),
    ToolDef(
        "create_maintenance_reminder",
        "write-proposals",
        "PROPOSE a reminder for the selected vehicle by date and/or mileage. Saves nothing until confirmed.",
        (
            USER,
            VEHICLE,
            ST,
            Param("due_date", "string", "Optional YYYY-MM-DD."),
            Param("due_mileage", "integer", "Optional odometer reading."),
            Param("note", "string", "Optional short note."),
        ),
    ),
)

TARGETS = ("read-tools", "write-proposals", "recalls")
BY_NAME = {t.name: t for t in TOOLS}


def gateway_tool_name(raw: str) -> str:
    """Gateway passes '<target_name>___<tool_name>'; return the tool name (three underscores, AWS docs)."""
    return raw.split("___", 1)[1] if "___" in raw else raw


def mcp_schema(tool: ToolDef) -> dict:
    """Tool definition as the Gateway expects it (name, description, inputSchema)."""
    return {
        "name": tool.name,
        "description": tool.description,
        "inputSchema": {
            "type": "object",
            "properties": {p.name: {"type": p.type, "description": p.description} for p in tool.params},
            "required": [p.name for p in tool.params if p.required],
        },
    }
