"""
One-off connection test. Run from the repo root:
    python -m app.try_databricks
You should see 2 rows from each of the 5 Gold tables.
"""

from app.api.data_access import GOLD, run_query

for table in ["customer_analytics", "customer_segments", "inventory_summary",
              "product_performance", "sales_summary"]:
    rows = run_query(f"SELECT * FROM {GOLD}.{table} LIMIT 2")
    print(table, "->", rows, "\n")
