# 0018 — Local Streamlit UI: server-side identity, click-only confirm, sanitised output

- Status: Accepted (2026-11-27)

## Context
Phase 7 adds a UI. It's the first component a person touches directly, so it's where identity starts, where "Confirm" really happens, and where model output reaches a browser.

## Decision
- **Identity:** a simulated sign-in restricted to a server-side allow-list (`DEV_USERS`). The backend refuses any other user id. Identity is never parsed from chat text.
- **Confirm:** the action-executor Lambda is invoked only from the Confirm button handler, with the session's user id. Cancel is client-side; the TTL cleans up.
- **Output:** model answers are rendered as Markdown with **images and raw HTML removed**. Markdown images are a known prompt-injection exfiltration channel: a poisoned document makes the model emit an image URL with data in the query string, and the browser fetches it.
- **Exposure:** bound to `127.0.0.1`, XSRF protection on, telemetry off. UI code and AWS/identity code are split (`app.py` / `backend.py`) so the security logic is unit-tested without a browser.
- **Conversation scope:** switching user or vehicle starts a new conversation and memory session.

## Alternatives
- **Host on App Runner/ECS behind Cognito:** real auth and TLS, but more infrastructure and cost, and V1 is explicitly local only.
- **Render answers as plain text:** safest, but loses links and formatting for citations.
- **Server-side Cancel (mark CANCELLED):** cleaner audit trail, but needs an executor change. Deferred; the TTL already covers expiry.

## Consequences
- Production needs JWT-based identity (Cognito) and a dedicated least-privilege app role. The backend interface (`ask`, `confirm`, `list_vehicles` with a trusted user id) stays the same.
- Links in answers stay clickable. Only images and HTML are stripped.
