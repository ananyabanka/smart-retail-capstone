"""
STEP P1-4  |  Platform: your laptop / VM (Python)

Makes the "source system" copy of the Olist data and plants deliberate errors in it,
so the Silver layer and the quality checks have real problems to catch in the demo.

Input : data/olist/            (the unzipped Kaggle files, never changed)
Output: data/source/           (copy with planted errors - this is what ingestion reads)
        docs/planted_errors.csv (list of every planted error, for checking later)

Run from the project folder:   python ingestion/plant_errors.py
"""
import os
import numpy as np
import pandas as pd

SRC, OUT = "data/olist", "data/source"
os.makedirs(OUT, exist_ok=True)
os.makedirs("docs", exist_ok=True)
rng = np.random.default_rng(7)          # fixed seed -> same errors every time
log = []


def read(name):
    # dtype=str + keep_default_na=False keeps every value exactly as it is in the file
    return pd.read_csv(f"{SRC}/{name}", dtype=str, keep_default_na=False, encoding="utf-8-sig")


def pick(df, n, exclude=()):
    pool = np.setdiff1d(df.index.to_numpy(), np.array(list(exclude), dtype=df.index.dtype))
    return list(rng.choice(pool, size=n, replace=False))


# ---------- orders: 50 duplicate rows + 15 missing customer IDs ----------
orders = read("olist_orders_dataset.csv")
dup_idx = pick(orders, 50)
miss_idx = pick(orders, 15, exclude=dup_idx)
for i in dup_idx:
    log.append(("orders", "duplicate_order", orders.at[i, "order_id"]))
for i in miss_idx:
    log.append(("orders", "missing_customer_id", orders.at[i, "order_id"]))
    orders.at[i, "customer_id"] = ""
orders = pd.concat([orders, orders.loc[dup_idx]], ignore_index=True)

# ---------- order items: 20 zero prices, 10 negative prices, 10 unknown products ----------
items = read("olist_order_items_dataset.csv")
zero_idx = pick(items, 20)
neg_idx = pick(items, 10, exclude=zero_idx)
unk_idx = pick(items, 10, exclude=zero_idx + neg_idx)
for i in zero_idx:
    log.append(("order_items", "price_zero", f"{items.at[i, 'order_id']}|{items.at[i, 'order_item_id']}"))
    items.at[i, "price"] = "0.00"
for i in neg_idx:
    log.append(("order_items", "price_negative", f"{items.at[i, 'order_id']}|{items.at[i, 'order_item_id']}"))
    items.at[i, "price"] = "-10.00"
for i in unk_idx:
    log.append(("order_items", "unknown_product", f"{items.at[i, 'order_id']}|{items.at[i, 'order_item_id']}"))
    items.at[i, "product_id"] = "UNKNOWN_PRODUCT"

# ---------- products: 30 messy category names ----------
products = read("olist_products_dataset.csv")
has_cat = products[products["product_category_name"] != ""]
for i in pick(has_cat, 30):
    log.append(("products", "messy_category", products.at[i, "product_id"]))
    products.at[i, "product_category_name"] = "  " + products.at[i, "product_category_name"].upper() + " "

# ---------- save ----------
orders.to_csv(f"{OUT}/olist_orders_dataset.csv", index=False)
items.to_csv(f"{OUT}/olist_order_items_dataset.csv", index=False)
products.to_csv(f"{OUT}/olist_products_dataset.csv", index=False)
for name in ["olist_customers_dataset.csv", "olist_order_payments_dataset.csv",
             "olist_order_reviews_dataset.csv", "olist_sellers_dataset.csv",
             "product_category_name_translation.csv"]:
    read(name).to_csv(f"{OUT}/{name}", index=False)

pd.DataFrame(log, columns=["table", "error_type", "record_key"]).to_csv("docs/planted_errors.csv", index=False)
print("Planted errors:")
print(pd.DataFrame(log, columns=["table", "error_type", "record_key"]).groupby(["table", "error_type"]).size())
