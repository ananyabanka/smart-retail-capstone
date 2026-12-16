# Databricks notebook source
# MAGIC %md
# MAGIC ## 03_gold – business-ready summary tables (Person 2)
# MAGIC The four tables below must match the agreed data contract (docs/data_contract.md),
# MAGIC because Person 3 (Snowflake, Power BI) and Person 4 (ML) build on them.
# MAGIC Note: Olist data ends in 2018, so "recent" means "relative to the last order in the data".

# COMMAND ----------

# MAGIC %run ./00_config

# COMMAND ----------

def save_gold(sql, table):
    df = spark.sql(sql)
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{GOLD}.{table}")
    print(f"gold.{table:<22} {spark.table(f'{GOLD}.{table}').count():>8} rows")

# COMMAND ----------

# 1. Sales summary: one row per month x category x customer state
save_gold(f"""
SELECT date_trunc('MONTH', o.purchase_ts)              AS month,
       p.category_en                                    AS category,
       o.customer_state                                 AS state,
       ROUND(SUM(i.price), 2)                           AS revenue,
       ROUND(SUM(i.freight_value), 2)                   AS freight,
       COUNT(DISTINCT o.order_id)                       AS orders,
       COUNT(*)                                         AS items,
       ROUND(SUM(i.price) / COUNT(DISTINCT o.order_id), 2) AS avg_order_value
FROM {SILVER}.orders o
JOIN {SILVER}.order_items i ON o.order_id = i.order_id
JOIN {SILVER}.products   p ON i.product_id = p.product_id
WHERE o.order_status NOT IN ('canceled', 'unavailable')
GROUP BY 1, 2, 3
""", "sales_summary")

# COMMAND ----------

# 2. Customer analytics: one row per real customer (customer_unique_id) - input for Person 4's segments
save_gold(f"""
WITH order_values AS (
    SELECT o.customer_unique_id, o.customer_state, o.order_id, o.purchase_ts, SUM(i.price) AS order_value
    FROM {SILVER}.orders o JOIN {SILVER}.order_items i ON o.order_id = i.order_id
    WHERE o.customer_unique_id IS NOT NULL
    GROUP BY 1, 2, 3, 4),
reviews AS (
    SELECT o.customer_unique_id, AVG(r.review_score) AS avg_review_score
    FROM {SILVER}.orders o JOIN {SILVER}.reviews r ON o.order_id = r.order_id
    GROUP BY 1),
ref AS (SELECT MAX(purchase_ts) AS ref_date FROM {SILVER}.orders)
SELECT v.customer_unique_id,
       MAX(v.customer_state)                                 AS state,
       MIN(v.purchase_ts)                                    AS first_order,
       MAX(v.purchase_ts)                                    AS last_order,
       DATEDIFF(MAX(ref.ref_date), MAX(v.purchase_ts))       AS recency_days,
       COUNT(DISTINCT v.order_id)                            AS num_orders,
       ROUND(SUM(v.order_value), 2)                          AS total_spend,
       ROUND(AVG(v.order_value), 2)                          AS avg_order_value,
       ROUND(MAX(r.avg_review_score), 2)                     AS avg_review_score
FROM order_values v
CROSS JOIN ref
LEFT JOIN reviews r ON v.customer_unique_id = r.customer_unique_id
GROUP BY v.customer_unique_id
""", "customer_analytics")

# COMMAND ----------

# 3. Product performance: one row per product
save_gold(f"""
WITH sales AS (
    SELECT product_id, COUNT(*) AS units_sold, ROUND(SUM(price), 2) AS revenue
    FROM {SILVER}.order_items GROUP BY product_id),
ratings AS (
    SELECT i.product_id, ROUND(AVG(r.review_score), 2) AS avg_rating, COUNT(r.review_id) AS num_reviews
    FROM (SELECT DISTINCT order_id, product_id FROM {SILVER}.order_items) i
    JOIN {SILVER}.reviews r ON i.order_id = r.order_id
    GROUP BY i.product_id)
SELECT p.product_id, p.category_en AS category,
       COALESCE(s.units_sold, 0) AS units_sold, COALESCE(s.revenue, 0) AS revenue,
       r.avg_rating, COALESCE(r.num_reviews, 0) AS num_reviews
FROM {SILVER}.products p
LEFT JOIN sales   s ON p.product_id = s.product_id
LEFT JOIN ratings r ON p.product_id = r.product_id
""", "product_performance")

# COMMAND ----------

# 4. Inventory summary: stock, sales speed (last 90 days of data), days of stock left, low-stock flag
save_gold(f"""
WITH ref AS (SELECT MAX(purchase_ts) AS ref_date FROM {SILVER}.orders),
recent AS (
    SELECT i.product_id, COUNT(*) AS units_90d
    FROM {SILVER}.order_items i
    JOIN {SILVER}.orders o ON i.order_id = o.order_id
    CROSS JOIN ref
    WHERE o.purchase_ts > ref.ref_date - INTERVAL 90 DAYS
    GROUP BY i.product_id)
SELECT inv.product_id, p.category_en AS category, inv.warehouse,
       inv.stock_on_hand, inv.reorder_level,
       ROUND(COALESCE(r.units_90d, 0) / 90.0, 3) AS avg_daily_sales,
       CASE WHEN COALESCE(r.units_90d, 0) = 0 THEN NULL
            ELSE ROUND(inv.stock_on_hand / (r.units_90d / 90.0), 1) END AS days_of_cover,
       inv.stock_on_hand <= inv.reorder_level AS low_stock_flag,
       inv.updated_ts
FROM {SILVER}.inventory inv
LEFT JOIN {SILVER}.products p ON inv.product_id = p.product_id
LEFT JOIN recent r ON inv.product_id = r.product_id
""", "inventory_summary")

# COMMAND ----------

display(spark.sql(f"SELECT * FROM {GOLD}.sales_summary ORDER BY month DESC, revenue DESC LIMIT 20"))
