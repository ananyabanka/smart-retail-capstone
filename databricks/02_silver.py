# Databricks notebook source
# MAGIC %md
# MAGIC ## 02_silver – clean, check and join (Person 2)
# MAGIC Rebuilds every Silver table from all of Bronze, so it is safe to re-run.
# MAGIC Bad rows are not deleted silently: they go to `quality.exceptions` with the rule they broke.

# COMMAND ----------

# MAGIC %run ./00_config

# COMMAND ----------

from functools import reduce
from pyspark.sql import functions as F
from pyspark.sql.window import Window

exceptions = []          # every rejected/flagged row is collected here


def to_exceptions(df, table, rule, key_cols):
    """Record rows that broke a rule (whole row kept as JSON for checking)."""
    exceptions.append(df.select(
        F.lit(table).alias("table_name"),
        F.lit(rule).alias("rule"),
        F.concat_ws("|", *[F.coalesce(F.col(c).cast("string"), F.lit("")) for c in key_cols]).alias("record_key"),
        F.to_json(F.struct(*[F.col(c) for c in df.columns])).alias("record"),
        F.current_timestamp().alias("detected_at"),
    ))


def reject(df, condition, table, rule, key_cols):
    """Send rows matching `condition` to exceptions and return the rest."""
    to_exceptions(df.filter(condition), table, rule, key_cols)
    return df.filter(~condition)


def keep_latest(df, keys, table):
    """One row per key (the most recently loaded); extra copies are logged as duplicates."""
    w = Window.partitionBy(*keys).orderBy(F.col("_bronze_loaded_at").desc(), F.col("_ingested_at").desc())
    ranked = df.withColumn("_rn", F.row_number().over(w))
    to_exceptions(ranked.filter("_rn > 1").drop("_rn"), table, "duplicate_removed", keys)
    return ranked.filter("_rn = 1").drop("_rn")


def drop_load_columns(df):
    """Keep _batch_id for lineage; drop the other loading columns."""
    return df.drop("_file", "_bronze_loaded_at", "_rescued_data", "_source", "_ingested_at")


def num(c, t="double"):
    return F.expr(f"try_cast(nullif(trim({c}), '') AS {t})")


def ts(c):
    return F.expr(f"try_to_timestamp(nullif(trim({c}), ''))")


def blank(c):
    return F.col(c).isNull() | (F.trim(F.col(c)) == "")


def save(df, table):
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{SILVER}.{table}")
    print(f"silver.{table:<14} {spark.table(f'{SILVER}.{table}').count():>8} rows")

# COMMAND ----------

# Customers and sellers
customers = keep_latest(spark.table(f"{BRONZE}.customers"), ["customer_id"], "customers")
customers = drop_load_columns(customers).select(
    "customer_id", "customer_unique_id", "customer_zip_code_prefix",
    F.initcap(F.trim("customer_city")).alias("customer_city"),
    F.upper(F.trim("customer_state")).alias("customer_state"), "_batch_id")
save(customers, "customers")

sellers = keep_latest(spark.table(f"{BRONZE}.sellers"), ["seller_id"], "sellers")
sellers = drop_load_columns(sellers).select(
    "seller_id", "seller_zip_code_prefix",
    F.initcap(F.trim("seller_city")).alias("seller_city"),
    F.upper(F.trim("seller_state")).alias("seller_state"), "_batch_id")
save(sellers, "sellers")

# COMMAND ----------

# Products: tidy category names and translate them to English
translation = (spark.table(f"{BRONZE}.category_translation")
               .select(F.lower(F.trim("product_category_name")).alias("category_pt"),
                       F.trim("product_category_name_english").alias("category_en"))
               .dropDuplicates(["category_pt"]))

products = drop_load_columns(keep_latest(spark.table(f"{BRONZE}.products"), ["product_id"], "products"))
products = (products
    .withColumn("category_pt", F.when(blank("product_category_name"), F.lit("unknown"))
                                .otherwise(F.lower(F.trim("product_category_name"))))
    .join(translation, "category_pt", "left")
    .select("product_id", "category_pt",
            F.coalesce("category_en", "category_pt").alias("category_en"),
            num("product_photos_qty", "int").alias("photos_qty"),
            num("product_weight_g").alias("weight_g"),
            num("product_length_cm").alias("length_cm"),
            num("product_height_cm").alias("height_cm"),
            num("product_width_cm").alias("width_cm"),
            "_batch_id"))
save(products, "products")

# COMMAND ----------

# Orders: remove duplicates, reject missing customers, fix dates, join customer details
orders = keep_latest(spark.table(f"{BRONZE}.orders"), ["order_id"], "orders")
orders = reject(orders, blank("customer_id"), "orders", "missing_customer_id", ["order_id"])
orders = drop_load_columns(orders).select(
    "order_id", "customer_id", F.lower(F.trim("order_status")).alias("order_status"),
    ts("order_purchase_timestamp").alias("purchase_ts"),
    ts("order_approved_at").alias("approved_ts"),
    ts("order_delivered_carrier_date").alias("delivered_carrier_ts"),
    ts("order_delivered_customer_date").alias("delivered_customer_ts"),
    ts("order_estimated_delivery_date").alias("estimated_delivery_ts"),
    "_batch_id")
orders = reject(orders, F.col("purchase_ts").isNull(), "orders", "bad_purchase_date", ["order_id"])

# flag (but keep) orders delivered before they were bought
to_exceptions(orders.filter(F.col("delivered_customer_ts") < F.col("purchase_ts")),
              "orders", "delivered_before_purchase", ["order_id"])

orders = orders.join(customers.drop("_batch_id"), "customer_id", "left")
save(orders, "orders")

# COMMAND ----------

# Order items: valid prices, known products, known orders
items = drop_load_columns(keep_latest(spark.table(f"{BRONZE}.order_items"), ["order_id", "order_item_id"], "order_items"))
items = items.select(
    "order_id", num("order_item_id", "int").alias("order_item_id"), "product_id", "seller_id",
    ts("shipping_limit_date").alias("shipping_limit_ts"),
    num("price").alias("price"), num("freight_value").alias("freight_value"), "_batch_id")
key = ["order_id", "order_item_id"]
items = reject(items, F.col("price").isNull() | (F.col("price") <= 0), "order_items", "price_not_positive", key)

unknown_product = items.join(products.select("product_id"), "product_id", "left_anti")
to_exceptions(unknown_product, "order_items", "unknown_product", key)
items = items.join(products.select("product_id"), "product_id", "left_semi")

orphan = items.join(orders.select("order_id"), "order_id", "left_anti")
to_exceptions(orphan, "order_items", "order_not_found", key)
items = items.join(orders.select("order_id"), "order_id", "left_semi")
save(items, "order_items")

# COMMAND ----------

# Payments and reviews
payments = drop_load_columns(keep_latest(spark.table(f"{BRONZE}.payments"), ["order_id", "payment_sequential"], "payments"))
payments = payments.select(
    "order_id", num("payment_sequential", "int").alias("payment_sequential"), "payment_type",
    num("payment_installments", "int").alias("payment_installments"),
    num("payment_value").alias("payment_value"), "_batch_id")
save(payments, "payments")

reviews = drop_load_columns(keep_latest(spark.table(f"{BRONZE}.reviews"), ["review_id", "order_id"], "reviews"))
reviews = reviews.select(
    "review_id", "order_id", num("review_score", "int").alias("review_score"),
    "review_comment_title", "review_comment_message",
    ts("review_creation_date").alias("review_created_ts"), "_batch_id")
reviews = reject(reviews, ~F.coalesce(F.col("review_score").between(1, 5), F.lit(False)),
                 "reviews", "bad_review_score", ["review_id", "order_id"])
save(reviews, "reviews")

# COMMAND ----------

# Inventory: latest stock level per product
inv = spark.table(f"{BRONZE}.inventory").withColumn("updated_ts", ts("updated_at"))
w = Window.partitionBy("product_id").orderBy(F.col("updated_ts").desc())
inventory = (inv.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1")
             .select("product_id", F.col("stock_on_hand").cast("int").alias("stock_on_hand"),
                     F.col("reorder_level").cast("int").alias("reorder_level"),
                     "warehouse", "updated_ts", "_batch_id"))
save(inventory, "inventory")

# COMMAND ----------

# Save the exceptions (rebuilt on every run) and show a summary
all_exceptions = reduce(lambda a, b: a.unionByName(b), exceptions)
all_exceptions.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{QUALITY}.exceptions")
display(spark.table(f"{QUALITY}.exceptions").groupBy("table_name", "rule").count().orderBy("table_name", "rule"))
