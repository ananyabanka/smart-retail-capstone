"""AI shopping assistant (LangGraph agent) with a customer profile card."""

import time

import streamlit as st

from ui_common import ApiError, api_get, api_post, brl, current_role, page_setup, short_id

page_setup("AI shopping assistant", "Ask about products, stock, your orders, recommendations and shop policies", "💬",
           roles=("admin", "customer"))
IS_ADMIN = current_role() == "admin"

SUGGESTIONS = [
    "How many orders have I placed and how much have I spent?",
    "What would you recommend for me?",
    "Show me popular sports products",
    "Can I return a damaged item?",
]


@st.cache_data(ttl=3600, show_spinner=False)
def load_customers():
    return api_get("/customers/demo")


@st.cache_data(ttl=600, show_spinner=False)
def load_profile(customer_id: str):
    return api_get(f"/customers/{customer_id}/profile")


if IS_ADMIN:
    # Admins can test the assistant as any demo customer.
    try:
        customers = load_customers()
    except ApiError as e:
        st.error(f"Could not load customers: {e}")
        st.stop()

# ---- who the assistant answers for + profile card ----------------------------------
with st.container(border=True):
    c1, c2 = st.columns([4, 1])
    if IS_ADMIN:
        customer_id = c1.selectbox("Test as demo customer (admin)", customers, format_func=short_id)
    else:
        # A customer is always themselves: the back end takes the ID from their login token.
        customer_id = st.session_state.get("my_customer_id", "")
        c1.markdown(f"**Your account:** {short_id(customer_id)}")
    c2.write("")
    c2.write("")
    if c2.button("Clear chat", width="stretch"):
        st.session_state.chat = []
        st.rerun()

    if st.session_state.get("customer") != customer_id:  # new customer -> fresh chat
        st.session_state.customer = customer_id
        st.session_state.chat = []

    try:
        p = load_profile(customer_id)
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Orders", p.get("num_orders", "–"))
        m2.metric("Total spend", brl(p.get("total_spend")))
        m3.metric("Avg. order value", brl(p.get("avg_order_value")))
        m4.metric("State", p.get("state") or "–")
        st.caption(f"Customer segment: **{p.get('segment') or 'not assigned'}** · "
                   f"Last order: {str(p.get('last_order') or '–')[:10]}")
    except ApiError:
        st.caption("Profile not available right now.")

# ---- conversation ----------------------------------------------------------------
for turn in st.session_state.chat:
    with st.chat_message(turn["role"]):
        st.markdown(turn["text"])
        if turn.get("tools") or turn.get("sources"):
            with st.expander("Sources and tools"):
                if turn.get("sources"):
                    st.markdown("**Documents:** " + "; ".join(turn["sources"]))
                if turn.get("tools"):
                    st.markdown("**Tools used:** " + ", ".join(f"`{t}`" for t in turn["tools"]))
                if turn.get("seconds"):
                    st.caption(f"Answered in {turn['seconds']:.1f} s")

if not st.session_state.chat:
    st.markdown("**Try one of these:**")
    cols = st.columns(len(SUGGESTIONS))
    for col, s in zip(cols, SUGGESTIONS):
        if col.button(s, width="stretch"):
            st.session_state.pending = s
            st.rerun()

question = st.chat_input("Ask about products, stock, your orders or returns")
question = question or st.session_state.pop("pending", None)

if question:
    st.session_state.chat.append({"role": "user", "text": question})
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        start = time.time()
        with st.spinner("Thinking - looking up the data..."):
            try:
                data = api_post("/assistant/ask", {"customer_id": customer_id, "question": question})
                answer = data.get("answer") or "Sorry, I couldn't find an answer."
                turn = {"role": "assistant", "text": answer, "tools": data.get("tools_used", []),
                        "sources": data.get("sources", []), "seconds": time.time() - start}
            except ApiError as e:
                turn = {"role": "assistant", "text": f"⚠️ {e}"}
    st.session_state.chat.append(turn)
    st.rerun()  # redraw the whole conversation, including the sources panel

st.caption("The assistant only sees the signed-in customer's own data and answers only from the shop's "
           "data and policy documents. It can make mistakes - check important details.")
