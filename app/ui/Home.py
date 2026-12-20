"""
Home.py - landing page of the Smart Retail app.

Run from the repo root (while uvicorn is running), or use run.bat:
    streamlit run app/ui/Home.py
"""

import streamlit as st

from ui_common import (ApiError, api_get, brl, brl_compact, current_role, logged_in, login_form,
                       page_setup, system_status)

page_setup("Smart Retail", "Analytics & AI shopping assistant on the Olist Gold data")

if not logged_in():
    st.write("Log in with the email the admin set up for you.")
    login_form()
    st.stop()

ROLE = current_role()
CAN = {  # which pages each role may open (the back end checks this too)
    "search": ROLE in ("admin", "analyst", "customer"),
    "assistant": ROLE in ("admin", "customer"),
    "analytics": ROLE in ("admin", "analyst"),
}
st.write(f"Welcome, **{st.session_state.name}**!")

status = system_status()
if status.get("status") != "ok":
    st.error("The back end is not running. Start it first (run.bat, or "
             "`uvicorn app.api.main:app --reload`), then click **Refresh status** in the sidebar.")
    st.stop()
if status.get("databricks") != "ok":
    st.warning("Databricks is not responding. Start the SQL Warehouse in Databricks, "
               "then click **Refresh status** in the sidebar.")

# ---- headline numbers (admin and analyst only) --------------------------------
if CAN["analytics"]:
    st.subheader("Business at a glance")
    try:
        with st.spinner("Loading headline numbers..."):
            t = api_get("/analytics/summary")["totals"]
        c1, c2, c3, c4 = st.columns(4)
        revenue, orders, items = t.get("revenue") or 0, t.get("orders") or 0, t.get("items") or 0
        c1.metric("Total revenue", brl_compact(revenue), help=brl(revenue))
        c2.metric("Orders", f"{orders:,}")
        c3.metric("Items sold", f"{items:,}")
        c4.metric("Avg. order value", brl(revenue / orders) if orders else "–")
    except ApiError as e:
        st.info(f"Headline numbers are not available right now. ({e})")

    st.divider()

# ---- what you can do --------------------------------------------------------
st.subheader("What you can do")
c1, c2, c3 = st.columns(3)
with c1:
    with st.container(border=True):
        st.markdown("#### 🔎 Product search")
        st.write("Find best-selling products by category and check live stock per warehouse.")
        if CAN["search"]:
            st.page_link("pages/1_Search.py", label="Open Search", icon="➡️")
with c2:
    with st.container(border=True):
        st.markdown("#### 💬 AI assistant")
        st.write("Ask about products, stock, your orders, recommendations, returns and delivery.")
        if CAN["assistant"]:
            st.page_link("pages/2_Assistant.py", label="Open Assistant", icon="➡️")
        else:
            st.caption("Not available for your role.")
with c3:
    with st.container(border=True):
        st.markdown("#### 📈 Analytics")
        st.write("Revenue trends and top categories, plus the full Power BI dashboard.")
        if CAN["analytics"]:
            st.page_link("pages/3_Analytics.py", label="Open Analytics", icon="➡️")
        else:
            st.caption("Not available for your role.")

st.divider()
with st.expander("How it works"):
    st.markdown(
        "- **Data:** the Gold tables built in Databricks (sales, customers, products, inventory, segments).\n"
        "- **Back end:** FastAPI - every screen goes through it; it never writes data (read-only).\n"
        "- **AI assistant:** a LangGraph agent using Databricks **GPT OSS 120B**. It picks one of five "
        "read-only tools, answers only from their results and names its sources.\n"
        "- **Policy answers:** a RAG chatbot over the shop's policy documents.\n"
        "- **Safety:** customers only ever see their own data; the customer comes from the login, never from the AI.\n"
        "- **Login:** email + password with three roles (admin, analyst, customer); every request to the "
        "back end carries a signed login token."
    )
