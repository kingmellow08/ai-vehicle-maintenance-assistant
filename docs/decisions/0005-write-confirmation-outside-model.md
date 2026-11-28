# 0005 — Write confirmation enforced outside the model (pending actions)

- Status: Accepted (2026-11-25)
- Date: 2026-11-25

## Context
Writes must require explicit user confirmation, enforced in the application or tool layer and not only through model instructions.

## Decision
The four write tools exposed via Gateway only **propose** a change. They validate input, check ownership, and store a `PendingActions` item (payload, payload hash, `user_id`, 15-minute TTL), returning `PENDING_CONFIRMATION`. Streamlit renders a confirmation card. On **Confirm**, the Streamlit server invokes the `action-executor` Lambda directly. That Lambda is not a Gateway target and the agent role cannot invoke it. It atomically flips `PENDING→EXECUTED` (conditional on `user_id` and expiry) and performs the idempotent conditional write.

## Alternatives considered
- **Prompt-only ("ask the user before writing"):** the model can be talked out of it, so it fails the requirement.
- **A `confirmed: bool` tool argument:** the model can set it itself.
- **Strands interrupt / human-in-the-loop within the agent loop:** viable, but the confirmation would still flow through the agent. Keeping the executor out of the model's reach is stronger and easier to test.

## Consequences
- A prompt injection cannot cause a write. An attacker gets at most a visible proposal the user must click.
- An extra table and Lambda. Slightly more UI work (confirmation cards).
