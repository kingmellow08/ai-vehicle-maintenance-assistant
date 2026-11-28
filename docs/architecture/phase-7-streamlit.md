# Phase 7: Streamlit web app (local only)

Status: **Built and tested (2026-11-27). Awaiting your live click-through** (`make ui`). No new AWS resources: the app reuses the deployed Runtime, executor Lambda and DynamoDB.

Concepts and knowledge checks: [`../learning-notes/phase-7-concepts.md`](../learning-notes/phase-7-concepts.md). Decision: [ADR-0018](../decisions/0018-local-ui-trust-boundary.md).

## 1. What it does
- **Sidebar:** simulated sign-in (dev users only), vehicle picker (from DynamoDB), odometer on file, "New conversation".
- **Chat:** your question goes to the hosted agent with the **app's** user_id, vehicle_id and session id.
- **Proposed changes** appear as cards with **Confirm** and **Cancel**. Confirm is the *only* path to the executor Lambda.
- **"How I answered"** shows the tools used, the number-check result, latency and tokens.

## 2. Architecture
```mermaid
flowchart LR
  B["Browser<br/>127.0.0.1:8501"] <--> S["Streamlit server (your machine)<br/>app.py: UI only<br/>backend.py: identity + AWS calls"]
  S -->|"list_vehicles(user)"| DDB[(DynamoDB vehicles)]
  S -->|"InvokeAgentRuntime (SigV4)<br/>{prompt, user_id, vehicle_id}"| RT["AgentCore Runtime"]
  RT --> GW["Gateway → tool Lambdas"]
  S -->|"Confirm click only<br/>{user_id, action_id}"| EX["λ action-executor"]
  EX --> DDB
```

## 3. Trust boundary (where each guarantee is enforced)
| Guarantee | Enforced by | Test |
|---|---|---|
| The user is who the app says | `backend._check_user` (sign-in limited to `DEV_USERS`); chat text never sets identity | `test_ask_sends_trusted_identity_not_chat_text`, `test_unknown_user_is_refused_everywhere` |
| Nothing saves without a click | Executor called only from the Confirm button handler | `test_nothing_is_saved_until_confirm_is_clicked`, `test_cancel_does_not_call_the_executor` |
| One user's data never shows for another | Switching user or vehicle resets the conversation and starts a new memory session; plus the Phase 4–6 checks behind it | `test_switching_user_starts_a_fresh_conversation` |
| Model output can't exfiltrate data via the browser | `safe_markdown` strips Markdown images and raw HTML before rendering | `test_safe_markdown` (4 cases) |
| Not reachable from the network | Binds `127.0.0.1`, XSRF protection on, usage stats off | Verified: the LAN IP connection was refused |
| No internals leak in errors | Generic message; no stack traces or request details | `test_agent_error_is_shown_without_details` |

## 4. Validation (actual)
- **Unit and UI tests:** 15 frontend tests (11 backend checks with fake AWS clients + 4 Streamlit `AppTest` UI tests with a fake backend). The full suite passes.
- **Startup:** `/_stcore/health` returned `ok`. The socket listens on `127.0.0.1:8599` only, and a connection to the machine's LAN IP was refused.
- **Real read-only lookup:** Alice → `2020 Toyota Camry, 30,200 mi`; Bob → `2020 Honda Civic, 41,000 mi`.
- **Not yet done:** a live chat through the browser. Each turn invokes the hosted agent (cents), so it's left for you to run with `make ui`.

## 5. Try it
```bash
make ui                      # opens on http://127.0.0.1:8501
```
1. Signed in as `user-alice`: "How much oil does my car take?" Expect a page citation.
2. "I got an oil change today for $75." A **Proposed change** card appears. Press **Confirm**, then ask "When was my last oil change?"
3. Switch to `user-bob`: the conversation resets and only the Civic is listed.
4. "Are there any recalls?" Expect "NHTSA lists … for 2020 Honda Civic vehicles … check your VIN".

## 6. Limitations (V1, by design)
- **The sign-in is simulated.** Production would use Amazon Cognito (or another OIDC provider): the server verifies a JWT and derives the user_id from it, and the Runtime and Gateway can validate the same token (ADR-0006).
- **Cancel is local.** The pending action stays in DynamoDB until its 15-minute TTL. It can only be confirmed by the same user, through this app.
- **The app uses your local AWS credentials.** Production would give the app server its own role with only `InvokeAgentRuntime` (this runtime), `lambda:InvokeFunction` (executor) and `dynamodb:Query` (vehicles).
- **Single-process, local.** There's no hosting, TLS or multi-user session store. Not for public exposure (CLAUDE.md §11).
