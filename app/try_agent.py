"""
One-off agent test (uses the real LLM and Databricks). Run from the repo root:
    python -m app.try_agent
First paste a real customer ID and product ID below (get them with try_databricks.py
or tools.demo_customers()).
"""

from dotenv import load_dotenv

load_dotenv()

from app.api.agent import ask  # noqa: E402

CUSTOMER = "<paste a real customer_unique_id>"
PRODUCT = "<paste a real product_id>"

for q in [
    "Show me popular health products",
    f"Is product {PRODUCT} in stock?",
    "How many orders have I placed and how much have I spent?",
    "What would you recommend for me?",
    "Can I return a damaged item?",
    "How long does delivery take to my state?",
    "Who won the cricket match?",
]:
    print(q, "->", ask(CUSTOMER, q), "\n")
