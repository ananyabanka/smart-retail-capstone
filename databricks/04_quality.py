# Databricks notebook source
# MAGIC %md
# MAGIC ## 04_quality – data-quality checks (Person 1)
# MAGIC Part A counts the problems that ARRIVED in Bronze (these should match docs/planted_errors.csv).
# MAGIC Part B checks that Silver is CLEAN. If any Silver check fails, the notebook stops with an
# MAGIC error, so the scheduled Workflow turns red and the team notices.
# MAGIC Every run is added to `quality.dq_results`, which Person 3 shows on the dashboard.

# COMMAND ----------

# MAGIC %run ./00_config

# COMMAND ----------

from datetime import datetime, timezone

run_ts = datetime.now(timezone.utc)
results = []


def check(layer, rule, checked_sql, failed_sql, must_be_zero):
    checked = spark.sql(checked_sql).first()[0]
    failed = spark.sql(failed_sql).first()[0]
    if must_be_zero:
        status = "PASS" if failed == 0 else "FAIL"
    else:
        status = "caught" if failed > 0 else "none found"
    results.append((run_ts, layer, rule, int(checked), int(failed), status))

# COMMAND ----------

# Part A - problems that arrived in the raw (Bronze) data
check("bronze", "duplicate_orders",
      f"SELECT COUNT(*) FROM {BRONZE}.orders",
      f"SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM {BRONZE}.orders", False)
check("bronze", "missing_customer_id",
      f"SELECT COUNT(*) FROM {BRONZE}.orders",
      f"SELECT COUNT(*) FROM {BRONZE}.orders WHERE customer_id IS NULL OR trim(customer_id) = ''", False)
check("bronze", "price_not_positive",
      f"SELECT COUNT(*) FROM {BRONZE}.order_items",
      f"SELECT COUNT(*) FROM {BRONZE}.order_items WHERE coalesce(try_cast(price AS DOUBLE), 0) <= 0", False)
check("bronze", "unknown_product",
      f"SELECT COUNT(*) FROM {BRONZE}.order_items",
      f"""SELECT COUNT(*) FROM {BRONZE}.order_items i
          LEFT ANTI JOIN {BRONZE}.products p ON i.product_id = p.product_id""", False)
check("bronze", "messy_category_name",
      f"SELECT COUNT(*) FROM {BRONZE}.products",
      f"""SELECT COUNT(*) FROM {BRONZE}.products
          WHERE product_category_name IS NOT NULL AND product_category_name <> lower(trim(product_category_name))""", False)

# COMMAND ----------

# Part B - Silver must be clean
check("silver", "no_duplicate_orders",
      f"SELECT COUNT(*) FROM {SILVER}.orders",
      f"SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM {SILVER}.orders", True)
check("silver", "every_order_has_customer",
      f"SELECT COUNT(*) FROM {SILVER}.orders",
      f"SELECT COUNT(*) FROM {SILVER}.orders WHERE customer_id IS NULL OR customer_unique_id IS NULL", True)
check("silver", "prices_positive",
      f"SELECT COUNT(*) FROM {SILVER}.order_items",
      f"SELECT COUNT(*) FROM {SILVER}.order_items WHERE price IS NULL OR price <= 0", True)
check("silver", "every_item_has_known_product",
      f"SELECT COUNT(*) FROM {SILVER}.order_items",
      f"""SELECT COUNT(*) FROM {SILVER}.order_items i
          LEFT ANTI JOIN {SILVER}.products p ON i.product_id = p.product_id""", True)
check("silver", "every_item_has_known_order",
      f"SELECT COUNT(*) FROM {SILVER}.order_items",
      f"""SELECT COUNT(*) FROM {SILVER}.order_items i
          LEFT ANTI JOIN {SILVER}.orders o ON i.order_id = o.order_id""", True)
check("silver", "required_fields_filled",
      f"SELECT COUNT(*) FROM {SILVER}.orders",
      f"SELECT COUNT(*) FROM {SILVER}.orders WHERE order_id IS NULL OR purchase_ts IS NULL", True)
check("silver", "category_names_clean",
      f"SELECT COUNT(*) FROM {SILVER}.products",
      f"SELECT COUNT(*) FROM {SILVER}.products WHERE category_pt <> lower(trim(category_pt))", True)

# Flag only (not a failure): order total vs payments differ by more than 1
check("silver", "order_total_matches_payment (flag)",
      f"SELECT COUNT(DISTINCT order_id) FROM {SILVER}.order_items",
      f"""SELECT COUNT(*) FROM (
            SELECT i.order_id, SUM(i.price + i.freight_value) AS items_total
            FROM {SILVER}.order_items i GROUP BY i.order_id) a
          JOIN (SELECT order_id, SUM(payment_value) AS paid FROM {SILVER}.payments GROUP BY order_id) b
            ON a.order_id = b.order_id
          WHERE abs(a.items_total - b.paid) > 1""", False)

# COMMAND ----------

schema = "run_ts timestamp, layer string, rule string, rows_checked long, rows_failed long, status string"
df = spark.createDataFrame(results, schema)
df.write.mode("append").saveAsTable(f"{QUALITY}.dq_results")
display(df)

failed = [r for r in results if r[5] == "FAIL"]
if failed:
    raise Exception(f"Data-quality checks failed: {[r[2] for r in failed]}")
print("All Silver checks passed.")
