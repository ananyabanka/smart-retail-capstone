# Databricks notebook source
# MAGIC %md
# MAGIC ## 00_config – shared settings (used by every notebook through `%run ./00_config`)
# MAGIC If your workspace does not let you create a catalog called `retail`, change CATALOG
# MAGIC to a catalog you can use (on Databricks Free Edition this is usually `workspace`).

# COMMAND ----------

CATALOG = "workspace"
BRONZE, SILVER, GOLD, QUALITY = f"{CATALOG}.bronze", f"{CATALOG}.silver", f"{CATALOG}.gold", f"{CATALOG}.quality"
LANDING = f"/Volumes/{CATALOG}/bronze/raw/landing"     # where Person 1 uploads the landing/ folder
print("Using catalog:", CATALOG, "| landing folder:", LANDING)
