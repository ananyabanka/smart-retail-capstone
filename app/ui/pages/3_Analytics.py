"""Sales analytics from the Gold sales_summary table, plus Person 3's Power BI report."""

import pandas as pd
import streamlit as st

from ui_common import POWER_BI_EMBED_URL, POWER_BI_URL, ApiError, api_get, brl, brl_compact, page_setup

page_setup("Sales analytics", "Revenue and orders from the Gold sales_summary table", "📈",
           roles=("admin", "analyst"))

# ---- Power BI report (Person 3) ---------------------------------------------------
def show_power_bi():
    st.subheader("Power BI dashboard")
    if POWER_BI_EMBED_URL:
        # "Embed report -> Website or portal" link: each viewer signs in with their own Power BI
        # account, so only people the report is shared with can see the data.
        st.caption("If the report asks you to sign in, use the Power BI work account the report is shared with.")
        if hasattr(st, "iframe"):  # newer Streamlit
            st.iframe(POWER_BI_EMBED_URL, height=650)
        else:                      # older Streamlit on a laptop
            import streamlit.components.v1 as components

            components.iframe(POWER_BI_EMBED_URL, height=650)
    if POWER_BI_URL:
        st.link_button("Open the full Power BI dashboard", POWER_BI_URL, type="primary")
    if not POWER_BI_EMBED_URL and not POWER_BI_URL:
        st.info("The Power BI report will appear here once POWER_BI_EMBED_URL (and POWER_BI_URL) "
                "are set in .env or in the Streamlit Cloud Secrets.")


try:
    with st.spinner("Loading analytics..."):
        data = api_get("/analytics/summary")
except ApiError as e:
    st.error(f"Could not load analytics: {e}")
    show_power_bi()  # the Power BI report does not need our back end
    st.stop()

# ---- KPIs -----------------------------------------------------------------------
t = data["totals"]
revenue, orders, items = t.get("revenue") or 0, t.get("orders") or 0, t.get("items") or 0
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total revenue", brl_compact(revenue), help=brl(revenue))
c2.metric("Orders", f"{orders:,}")
c3.metric("Items sold", f"{items:,}")
c4.metric("Avg. order value", brl(revenue / orders) if orders else "–")

# ---- charts ---------------------------------------------------------------------
by_month = pd.DataFrame(data["by_month"])
top = pd.DataFrame(data["top_categories"])

tab1, tab2, tab3 = st.tabs(["Revenue by month", "Top categories", "Data"])
with tab1:
    if by_month.empty:
        st.info("No monthly data.")
    else:
        by_month["month"] = pd.to_datetime(by_month["month"])
        st.line_chart(by_month, x="month", y="revenue", y_label="Revenue (R$)", x_label="Month")
with tab2:
    if top.empty:
        st.info("No category data.")
    else:
        st.bar_chart(top, x="category", y="revenue", y_label="Revenue (R$)", x_label="Category",
                     horizontal=True)
with tab3:
    c1, c2 = st.columns(2)
    c1.markdown("**Revenue by month**")
    c1.dataframe(by_month, hide_index=True, width="stretch",
                 column_config={"revenue": st.column_config.NumberColumn("Revenue (R$)", format="localized")})
    c2.markdown("**Top 10 categories**")
    c2.dataframe(top, hide_index=True, width="stretch",
                 column_config={"revenue": st.column_config.NumberColumn("Revenue (R$)", format="localized")})

st.divider()
show_power_bi()
