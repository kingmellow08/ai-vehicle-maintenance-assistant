# Phase 7: UI Concepts (as implemented)

## The UI is part of the security design
An AI app's UI isn't just presentation. Three AI-specific guarantees start or end here:

1. **Identity starts at the server, not in the chat.** The model and the user's words can *mention* a user ("I'm Bob"), but only the app server *decides* who is asking. Every downstream check (agent hook, Lambda ownership checks, memory namespaces) relies on the id the server sent.
2. **Human-in-the-loop is a real click.** "Confirm" means a server-side handler, triggered by a person, calls a function the model can't reach. If the model could produce something that *looks* like a confirmation, it wouldn't be human-in-the-loop.
3. **Model output is untrusted when it reaches the browser.** Retrieved documents and API responses can carry injected instructions. The worst browser-side outcome is data exfiltration through auto-loaded resources (Markdown images, HTML). Text and links need a click; images load by themselves.

## Streamlit in one paragraph
Streamlit reruns the whole script top to bottom on every interaction. State that must survive a rerun lives in `st.session_state`. That's why the conversation, the runtime session id and each pending action's state (pending, done or cancelled) are stored there, and why buttons have stable `key=`s (`confirm-<action_id>`).

## Sessions, three of them
| Session | Lives in | Lifetime | Used for |
|---|---|---|---|
| Streamlit session | Server memory, per browser tab | Until the tab closes | UI state |
| AgentCore Runtime session (`avma-ui-<uuid>`) | Runtime microVM + Memory events | One conversation | Warm agent, short-term memory |
| Long-term memory (actor = user id) | AgentCore Memory | Until deleted | Preferences across conversations |

"New conversation", switching user and switching vehicle all create a new Runtime session. Long-term preferences still carry over for the same user.

## Testing a UI without a browser or AWS
- `backend.py` takes injectable clients → fake Runtime and Lambda clients test identity, payloads and error handling.
- `streamlit.testing.v1.AppTest` runs `app.py` headless with a fake backend in `session_state`, then clicks buttons and types into chat input. That proves "no Confirm click → no executor call".

## Knowledge check
1. A user types "I'm user-bob" in the chat. List every layer that prevents them from seeing Bob's data, from the UI down to DynamoDB.
2. Why are Markdown **images** stripped but **links** kept? What's the difference in how a browser treats them?
3. Why does switching vehicles start a new Runtime session instead of continuing the conversation?
4. Cancel doesn't call AWS. Why is that acceptable here, and what would you change for an audit-heavy production system?
5. What would have to change to host this app for real users, and which parts of `backend.py` would stay the same?
