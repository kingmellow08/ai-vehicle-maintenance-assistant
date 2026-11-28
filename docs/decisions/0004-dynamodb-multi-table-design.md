# 0004 — DynamoDB: four access-pattern-driven tables

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Context
Entities: vehicles, maintenance records, reminders, plus the pending actions required by ADR-0005. Access patterns AP1–AP13 are in phase-0-architecture.md §6.

## Decision
Use four tables: `Vehicles(user_id, vehicle_id)`, `MaintenanceRecords(vehicle_id, {date}#{id})` with GSI1 `{vehicle_id}#{service_type}` / `service_date`, `Reminders(vehicle_id, reminder_id)` with a sparse `open_due_date` GSI, and `PendingActions(action_id)` with TTL. All on-demand with PITR.

## Alternatives considered
- **Single-table design:** idiomatic for DynamoDB experts and needs fewer tables. It is harder to learn from and, crucially, prevents **table-level least-privilege IAM**: the read-tools Lambda gets read-only access and the proposals Lambda can only write `PendingActions`. Leading-key conditions (`dynamodb:LeadingKeys`) could partly recover that, but add complexity.
- **Records as embeddings:** rejected. Exact lookups, sums, conditional writes, and transactions are not vector-search operations.

## Consequences
- Clear per-table IAM boundaries. User-level expense totals need N queries (one per vehicle), which is fine for consumer scale.
- `TransactWriteItems` across `MaintenanceRecords` and `Vehicles` for "add record + bump mileage".
