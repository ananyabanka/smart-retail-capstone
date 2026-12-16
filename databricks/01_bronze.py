# Databricks notebook source
# MAGIC %md
# MAGIC ## 01_bronze – exact raw copy of every source (Person 2)
# MAGIC `COPY INTO` loads only files it has not loaded before, so re-running this notebook
# MAGIC after a new batch arrives adds just the new batch. Nothing is changed or fixed here.

# COMMAND ----------

# MAGIC %run ./00_config

# COMMAND ----------

TABLES = {
    "customers": "CSV", "products": "CSV", "sellers": "CSV", "category_translation": "CSV",
    "orders": "CSV", "order_items": "CSV", "payments": "CSV", "reviews": "CSV",
    "inventory": "JSON",
}
CSV_OPTIONS = "FORMAT_OPTIONS ('header' = 'true', 'multiLine' = 'true', 'escape' = '\"')"

for table, fmt in TABLES.items():
    options = CSV_OPTIONS if fmt == "CSV" else ""
    spark.sql(f"CREATE TABLE IF NOT EXISTS {BRONZE}.{table}")
    spark.sql(f"""
        COPY INTO {BRONZE}.{table}
        FROM (SELECT *, current_timestamp() AS _bronze_loaded_at, _metadata.file_path AS _file
              FROM '{LANDING}/{table}/')
        FILEFORMAT = {fmt}
        {options}
        COPY_OPTIONS ('mergeSchema' = 'true')
    """)

# COMMAND ----------

# Row counts per table (screenshot this as evidence)
counts = [(t, spark.table(f"{BRONZE}.{t}").count()) for t in TABLES]
display(spark.createDataFrame(counts, ["bronze_table", "rows"]))
