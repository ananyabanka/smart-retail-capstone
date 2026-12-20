"""Product search + stock check."""

import pandas as pd
import streamlit as st

from ui_common import ApiError, api_get, page_setup

page_setup("Product search", "Best-selling products by category, with live stock per warehouse", "🔎",
           roles=("admin", "analyst", "customer"))

POPULAR = ["health", "sports", "bed", "furniture", "computers", "toys", "watches", "auto"]

# ---- search form --------------------------------------------------------------
with st.form("search"):
    c1, c2 = st.columns([3, 1])
    category = c1.text_input("Category", value=st.session_state.get("category", "health"),
                             help="One word, e.g. health, sports, toys, furniture")
    c2.write("")  # line the button up with the text box
    c2.write("")
    submitted = c2.form_submit_button("Search", type="primary", width="stretch")
st.caption("Popular: " + " · ".join(POPULAR))

if submitted:
    st.session_state.category = category.strip()
    try:
        with st.spinner("Searching..."):
            st.session_state.results = api_get("/products/search", {"category": category.strip()})
    except ApiError as e:
        st.session_state.results = None
        st.error(f"Search failed: {e}")

results = st.session_state.get("results")
if results is not None:
    if not results:
        st.info("No products found for that category. Try another word from the list above.")
    else:
        df = pd.DataFrame(results)
        st.subheader(f"Top {len(df)} products in “{st.session_state.category}”")
        st.dataframe(
            df,
            hide_index=True,
            width="stretch",
            column_order=["product_id", "category", "units_sold", "revenue", "avg_rating", "num_reviews"],
            column_config={
                "product_id": st.column_config.TextColumn("Product ID", width="large"),
                "category": "Category",
                "units_sold": st.column_config.NumberColumn("Units sold", format="%d"),
                "revenue": st.column_config.NumberColumn("Revenue (R$)", format="localized"),
                "avg_rating": st.column_config.ProgressColumn("Avg. rating", min_value=0, max_value=5,
                                                              format="%.2f ★"),
                "num_reviews": st.column_config.NumberColumn("Reviews", format="%d"),
            },
        )
        st.session_state.product_choices = df["product_id"].tolist()

st.divider()

# ---- stock check --------------------------------------------------------------
st.subheader("Check stock")
choices = st.session_state.get("product_choices", [])
c1, c2 = st.columns([3, 1])
if choices:
    pid = c1.selectbox("Product (from your search)", choices)
else:
    pid = c1.text_input("Product ID", placeholder="Paste a product ID")
c2.write("")
c2.write("")
check = c2.button("Check stock", width="stretch")

if check and pid:
    try:
        with st.spinner("Checking stock..."):
            rows = api_get(f"/stock/{pid}")
    except ApiError as e:
        rows = None
        st.error(f"Stock check failed: {e}")
    if rows == []:
        st.warning("No stock record for this product.")
    elif rows:
        stock = pd.DataFrame(rows)
        total = int(stock["stock_on_hand"].sum())
        low = int(stock["low_stock_flag"].fillna(False).sum())
        m1, m2, m3 = st.columns(3)
        m1.metric("Units on hand (all warehouses)", f"{total:,}")
        m2.metric("Warehouses", len(stock))
        m3.metric("Low-stock warehouses", low)
        if low:
            st.warning("Some warehouses are low on stock for this product.")
        st.dataframe(
            stock,
            hide_index=True,
            width="stretch",
            column_order=["warehouse", "stock_on_hand", "reorder_level", "days_of_cover",
                          "low_stock_flag", "updated_ts"],
            column_config={
                "warehouse": "Warehouse",
                "stock_on_hand": st.column_config.NumberColumn("On hand", format="%d"),
                "reorder_level": st.column_config.NumberColumn("Reorder level", format="%d"),
                "days_of_cover": st.column_config.NumberColumn("Days of cover", format="%.1f"),
                "low_stock_flag": st.column_config.CheckboxColumn("Low stock"),
                "updated_ts": "Last updated",
            },
        )
