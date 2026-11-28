"""Streamlit UI (Phase 7). Run with `make ui` (binds to 127.0.0.1 only).

The UI is deliberately thin: identity, AWS calls and output sanitising live in backend.py.
"""

from __future__ import annotations

import streamlit as st

from application.frontend.backend import Backend, Config, new_session_id, safe_markdown

st.set_page_config(page_title="Vehicle Maintenance Assistant", page_icon="🚗", layout="centered")

RESULT_TEXT = {
    "EXECUTED": ("success", "Saved."),
    "ALREADY_EXECUTED": ("info", "This was already saved."),
    "REJECTED": ("error", "Not saved"),
    "ERROR": ("error", "Not saved"),
}


def backend() -> Backend:
    if "backend" not in st.session_state:  # tests inject a fake here
        st.session_state.backend = Backend(Config.from_env())
    return st.session_state.backend


def reset_conversation() -> None:
    st.session_state.session_id = new_session_id()
    st.session_state.messages = []  # [{"role", "content", "meta", "actions": [action_id]}]
    st.session_state.actions = {}  # action_id -> {"summary", "state", "result"}


def on_identity_change() -> None:
    st.session_state.pop("vehicle_id", None)
    reset_conversation()


try:
    be = backend()
except RuntimeError as e:
    st.error(str(e))
    st.stop()

if "session_id" not in st.session_state:
    reset_conversation()

# ---------------- sidebar: who and which car ----------------
with st.sidebar:
    st.header("🚗 Your garage")
    user_id = st.selectbox(
        "Signed in as (dev sign-in)",
        be.cfg.dev_users,
        key="user_id",
        on_change=on_identity_change,
        help="Local development stand-in for a real login. The app, not the chat, decides who you are.",
    )
    vehicles = be.list_vehicles(user_id)
    if not vehicles:
        st.info("No vehicles yet. Run `make seed-dev` to add sample data.")
        st.stop()
    by_id = {v["vehicle_id"]: v for v in vehicles}
    vehicle_id = st.selectbox(
        "Vehicle",
        list(by_id),
        format_func=lambda vid: by_id[vid]["label"],
        key="vehicle_id",
        on_change=reset_conversation,
    )
    st.caption(f"Odometer on file: {by_id[vehicle_id]['mileage']}")
    if st.button("New conversation", width="stretch"):
        reset_conversation()
        st.rerun()
    st.divider()
    st.caption(
        "Answers about the manual cite their page. Records come from your saved history. "
        "Nothing is saved until you press **Confirm**. Recalls are listed by model and year; "
        "check your VIN at nhtsa.gov/recalls."
    )

st.title("Vehicle Maintenance Assistant")
st.caption(f"Asking about your **{by_id[vehicle_id]['label']}**")


# ---------------- conversation ----------------
def render_action(action_id: str) -> None:
    act = st.session_state.actions[action_id]
    with st.container(border=True):
        st.markdown(f"**Proposed change:** {safe_markdown(act['summary'])}")
        if act["state"] == "pending":
            c1, c2, _ = st.columns([1, 1, 3])
            if c1.button("✅ Confirm", key=f"confirm-{action_id}", type="primary"):
                with st.spinner("Saving…"):
                    result = be.confirm(user_id, action_id)
                act["result"] = result
                act["state"] = "done"
                st.rerun()
            if c2.button("Cancel", key=f"cancel-{action_id}"):
                act["state"] = "cancelled"
                st.rerun()
            st.caption("Expires automatically in 15 minutes if not confirmed.")
        elif act["state"] == "cancelled":
            st.caption("Cancelled: nothing was saved.")
        else:
            kind, label = RESULT_TEXT.get(act["result"].get("status"), ("error", "Not saved"))
            message = act["result"].get("message")
            getattr(st, kind)(f"{label} {message}" if kind == "error" and message else label)


def render_meta(meta: dict) -> None:
    if not meta:
        return
    with st.expander("How I answered", expanded=False):
        tools = [t.split("___")[-1] for t in meta.get("tool_calls", [])]
        st.markdown(f"**Tools used:** {', '.join(tools) if tools else 'none'}")
        g = meta.get("grounding") or {}
        if g.get("rewritten"):
            st.markdown("**Number check:** an unsupported figure was found and the answer was rewritten.")
        elif g.get("checked"):
            st.markdown("**Number check:** every figure came from a tool or your message.")
        usage = meta.get("usage") or {}
        st.caption(f"{meta.get('latency_ms', '?')} ms · {usage.get('inputTokens', '?')} in / {usage.get('outputTokens', '?')} out tokens")


for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"] if msg["role"] == "user" else safe_markdown(msg["content"]))
        if msg["role"] == "assistant":
            render_meta(msg.get("meta"))
            for action_id in msg.get("actions", []):
                render_action(action_id)

prompt = st.chat_input("Ask about maintenance, costs, recalls, or log a service…")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.spinner("Thinking…"):
        try:
            out = be.ask(user_id, vehicle_id, st.session_state.session_id, prompt)
        except Exception:  # network/AWS errors: never show stack traces or request details to the user
            out = {"status": "error", "error": "service_unavailable"}
    if out.get("status") == "success":
        action_ids = []
        for a in out.get("pending_actions", []):
            st.session_state.actions[a["action_id"]] = {"summary": a.get("summary", ""), "state": "pending", "result": {}}
            action_ids.append(a["action_id"])
        st.session_state.messages.append({"role": "assistant", "content": out.get("answer", ""), "meta": out, "actions": action_ids})
    else:
        st.session_state.messages.append(
            {"role": "assistant", "content": f"Sorry, something went wrong ({out.get('error', 'unknown error')}). Please try again."}
        )
    st.rerun()
