# Phase 4: Concepts (as implemented)

## Facts vs. documents vs. memory
| Question | Source of truth | Why |
|---|---|---|
| "When was my last oil change?" | DynamoDB (GSI, newest, Limit 1) | Exact, per-user, consistent |
| "How much did I spend?" | DynamoDB + `Decimal` code | Arithmetic must be exact; LLMs aren't calculators |
| "What's due at 60,000 mi?" | Structured schedule (JSON) + code | Near-duplicate pages defeat semantic search |
| "What does the brake light mean?" | Knowledge Base (RAG) | Unstructured prose, cited |

## Ownership by key design
`vehicles` uses `PK=user_id, SK=vehicle_id`. A `GetItem` needs both, so "not yours" and "doesn't exist" are the same response: no ID probing, no extra authorisation query.

## Idempotency and atomicity
- IDs of created items derive from the **action id**, and writes use `attribute_not_exists`: a retried transaction can't create duplicates.
- One `TransactWriteItems` consumes the confirmation **and** applies the change. Either both happen or neither.
- Condition `current_mileage <= :new` encodes a business rule (odometers don't go backwards) in the database.

## Why confirmation is enforced outside the model
The write tool's only power is `PutItem` on `pending-actions`. Execution needs a second, human-initiated call the model can't make. In Phase 5 this maps to separate Lambda roles: write-proposals can't write records, and only the executor can.

## Deterministic guards around a probabilistic model
- **Before** the model: validation (Pydantic), identity from state, ownership checks.
- **After** the model: the numeric grounding check (ADR-0016). It caught model arithmetic ("29,900 miles away") and invented intervals.
- Prompts still matter, but every rule that *must* hold has a code-level check.

## Knowledge check
1. Why is `vehicle_service = "{vehicle_id}#{service_type}"` a GSI partition key instead of filtering history by `service_type`? What would the filter cost as history grows?
2. A user double-clicks Confirm. Walk through both executions: which condition stops the second, and what does the user see?
3. Why does `execute_action` re-check `payload_hash`, and what attack does that stop?
4. The Honda answer said "code B typically means oil change and tire rotation". Why didn't the grounding check catch it, and what would?
5. Why did the moto tests fail with `unhashable type: 'dict'`, and why is that failure a good outcome?
