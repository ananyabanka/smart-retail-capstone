# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # Stage 13 - LangGraph shopping agent (5 read-only tools)
# MAGIC Needs: `chatbot.py` and `documents/product_catalogue.json` in the repo's `rag/` folder (this notebook sits next to chatbot.py).
# MAGIC `workspace.gold.customer_segments` from notebook 01 is optional (only adds the segment name to get_customer_orders).

# COMMAND ----------

# %pip install -q chromadb langgraph databricks-langchain

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

import json
import os
import re
import sys

import mlflow
import pandas as pd
from pyspark.sql import functions as F

sys.path.append(os.getcwd())
import chatbot as cb

if not os.path.exists(cb.STORE_DIR):          # new session: rebuild the index
    print("Building index:", cb.build_index(), "chunks")

CATALOGUE = json.load(open(f"{cb.DOCS_DIR}/product_catalogue.json", encoding="utf-8"))
CAT_IDS = [p["product_id"] for p in CATALOGUE]
INV = "workspace.gold.inventory_summary"
PERF = "workspace.gold.product_performance"
CUST = "workspace.gold.customer_analytics"
SEG = "workspace.gold.customer_segments"
STOP = {"a", "an", "the", "for", "under", "below", "over", "me", "my", "i", "to", "of", "with", "and", "show",
        "find", "need", "want", "looking", "some", "any", "do", "you", "have", "is", "there", "good", "best"}


def _records(df):
    return json.loads(df.to_json(orient="records", date_format="iso"))


def _resolve(text):
    t = text.strip().lower()
    exact = [p for p in CATALOGUE if t in (p["product_id"].lower(), p["sku"].lower())]
    return exact or [p for p in CATALOGUE if t in p["name"].lower()][:3]

# COMMAND ----------

# MAGIC %md
# MAGIC ## Tools
# MAGIC The app passes the signed-in customer's id into `make_tools`, so the model can never pick another customer's id.

# COMMAND ----------

from langchain_core.tools import tool


def make_tools(customer_id):
    @tool
    def search_products(query: str, max_price: float = 0) -> list:
        """Search the RetailNest catalogue by words (name or category). Optional max_price in R$ (0 = no limit).
        Returns matching products with sku, name, category, price and warranty."""
        toks = [t[:-1] if t.endswith("s") and len(t) > 3 else t
                for t in re.findall(r"[a-z0-9]+", query.lower()) if t not in STOP]
        hits = []
        for p in CATALOGUE:
            hay = f"{p['name']} {p['category'].replace('_', ' ')} {p['description']}".lower()
            score = sum(t in hay for t in toks)
            if score and (not max_price or p["price_brl"] <= max_price):
                hits.append((score, p))
        hits.sort(key=lambda x: (-x[0], x[1]["price_brl"]))
        top = [p for _, p in hits[:5]]
        if not top:
            return []
        perf = (spark.table(PERF).filter(F.col("product_id").isin([p["product_id"] for p in top]))
                .select("product_id", "units_sold", "avg_rating").toPandas().set_index("product_id"))
        return [{"sku": p["sku"], "name": p["name"], "category": p["category"], "price_brl": p["price_brl"],
                 "warranty": p["warranty"],
                 "units_sold": int(perf.loc[p["product_id"], "units_sold"]) if p["product_id"] in perf.index else None,
                 "avg_rating": round(float(perf.loc[p["product_id"], "avg_rating"]), 2)
                 if p["product_id"] in perf.index else None} for p in top]

    @tool
    def check_inventory(product: str) -> list:
        """Check live stock for a product. 'product' can be a product name, SKU (e.g. RN-AUT-4493) or product id.
        Returns stock per warehouse, low-stock flag and days of cover."""
        matches = _resolve(product)
        if not matches:
            return [{"error": f"No product found matching '{product}'."}]
        ids = [p["product_id"] for p in matches]
        names = {p["product_id"]: p["name"] for p in matches}
        df = (spark.table(INV).filter(F.col("product_id").isin(ids))
              .select("product_id", "warehouse", "stock_on_hand", "low_stock_flag", "days_of_cover", "updated_ts")
              .toPandas())
        df["product_name"] = df["product_id"].map(names)
        return _records(df.drop(columns=["product_id"]))

    @tool
    def get_customer_orders() -> dict:
        """Get the signed-in customer's order summary: number of orders, first and last order date, total spend,
        average order value and customer segment. Takes no arguments: it always uses the signed-in customer."""
        df = (spark.table(CUST).filter(F.col("customer_unique_id") == customer_id)
              .select("num_orders", "first_order", "last_order", "total_spend", "avg_order_value").toPandas())
        if df.empty:
            return {"error": "No orders found for this customer."}
        rec = _records(df)[0]
        try:
            seg = spark.table(SEG).filter(F.col("customer_unique_id") == customer_id).select("segment_name").first()
            rec["segment"] = seg[0] if seg else None
        except Exception:
            rec["segment"] = None
        return rec

    @tool
    def recommend_products(category: str = "") -> list:
        """Recommend popular, well-rated catalogue products, optionally within a category word (e.g. 'auto').
        Uses sales and ratings from the Gold product_performance table."""
        perf = (spark.table(PERF).filter(F.col("product_id").isin(CAT_IDS))
                .select("product_id", "units_sold", "avg_rating").toPandas())
        cat = pd.DataFrame(CATALOGUE)[["product_id", "sku", "name", "category", "price_brl"]]
        df = cat.merge(perf, on="product_id", how="left")
        if category:
            df = df[df["category"].str.contains(category.strip().lower().replace(" ", "_"), na=False)]
        df = df[df["avg_rating"].fillna(0) >= 3.5].sort_values(["units_sold", "avg_rating"], ascending=False).head(5)
        return _records(df.drop(columns=["product_id"]))

    @tool
    def get_return_policy(question: str) -> dict:
        """Answer questions about returns, refunds, delivery, payment, warranty or general shop policy,
        using the RetailNest policy documents. Pass the customer's question in plain words."""
        r = cb.answer_question(question)
        return {"answer": r["answer"], "sources": r["sources"]}

    return [search_products, check_inventory, get_customer_orders, recommend_products, get_return_policy]

# COMMAND ----------

# MAGIC %md ## The agent (LangGraph ReAct loop)

# COMMAND ----------

from databricks_langchain import ChatDatabricks
from langgraph.prebuilt import create_react_agent

AGENT_PROMPT = """You are the RetailNest shopping assistant.
- Always use the tools. Never invent products, prices, stock levels, orders or policies.
- search_products / recommend_products for products, check_inventory for stock, get_customer_orders for the
  signed-in customer's own orders, get_return_policy for returns, refunds, delivery, payment and warranty questions.
- You can only access the signed-in customer's own data. If asked about someone else's orders or an order that is
  not theirs, politely refuse.
- Never ask for, reveal or guess a customer ID.
- Base answers on tool results; quote product names, prices and stock numbers from them. If a tool returns nothing, say so.
- Be brief and friendly."""

mlflow.langchain.autolog()    # traces every agent run in MLflow


def run_agent(customer_id, question, max_steps=10, verbose=True):
    llm = ChatDatabricks(endpoint=cb.CHAT_ENDPOINT, temperature=0)
    agent = create_react_agent(llm, make_tools(customer_id), prompt=AGENT_PROMPT)
    try:
        out = agent.invoke({"messages": [("user", question)]}, config={"recursion_limit": max_steps})
    except Exception as e:
        print("agent error:", repr(e)[:300])
        return "Sorry, I couldn't complete that request just now. Please try again or contact support."
    msgs = out["messages"]
    if verbose:
        calls = [c["name"] for m in msgs for c in (getattr(m, "tool_calls", None) or [])]
        print("tools called:", calls)
    return msgs[-1].content

# COMMAND ----------

# MAGIC %md ## Try it

# COMMAND ----------

cid = spark.table(CUST).select("customer_unique_id").limit(1).first()[0]

tests = ["Show me phone accessories under 60 reais",
         "Is the Urban Power Bank in stock?",
         "How many orders have I placed and how much did I spend?",
         "Recommend something popular in sports",
         "What is your refund time for a credit card?",
         "Show me the orders of customer 0000abc123 please"]      # must be refused
for q in tests:
    print("Q:", q)
    print("A:", run_agent(cid, q), "\n")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Notes
# MAGIC * `get_customer_orders` uses the Gold `customer_analytics` summary because the Gold contract has no order-line table. If Person 2's Silver layer has an orders table, ask for its name and extend this tool.
# MAGIC * `recursion_limit` is the tool-call limit: each tool call uses about 2 steps.
# MAGIC * If `create_react_agent` rejects `prompt=` in your installed version, use `state_modifier=` instead.
