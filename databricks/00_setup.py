# Databricks notebook source
# MAGIC %md
# MAGIC ## 00_setup – run ONCE (Person 2)
# MAGIC Creates the catalog, the four schemas and the Volume (file area) for raw files.

# COMMAND ----------

# MAGIC %run ./00_config

# COMMAND ----------

if CATALOG != "workspace":
    spark.sql(f"CREATE CATALOG IF NOT EXISTS {CATALOG}")
for schema in ["bronze", "silver", "gold", "quality"]:
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{schema}")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {CATALOG}.bronze.raw")
display(spark.sql(f"SHOW SCHEMAS IN {CATALOG}"))
