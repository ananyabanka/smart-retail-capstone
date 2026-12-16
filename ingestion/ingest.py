"""
STEP P1-7 / P1-13 / P1-17  |  Platform: your laptop / VM (Python)

Loads NEW data from the source system into landing/<table>/ and stamps every row with:
  _ingested_at  when it was loaded (UTC)
  _source       which file or API it came from
  _batch_id     which run loaded it

A checkpoint file (ingestion/checkpoint.json) remembers how far the last run got,
so each run only loads records that are newer than the last one.

--until simulates "today" in the source system, so we can show two separate loads:
    python ingestion/ingest.py --until 2017-12-31     # batch 1: orders up to end of 2017
    python ingestion/ingest.py --until 2018-12-31     # batch 2: only the 2018 orders
    python ingestion/ingest.py --reset                # start again from scratch

The stock API must be running for the inventory part:  uvicorn stock_api.main:app --port 8001
"""
import argparse
import json
import os
import uuid
from datetime import datetime, timezone

import pandas as pd
import requests

SOURCE = "data/source"
LANDING = "landing"
CHECKPOINT = "ingestion/checkpoint.json"
API = os.getenv("STOCK_API_URL", "http://localhost:8001")
START = {"orders_loaded_until": "1900-01-01 00:00:00",
         "inventory_loaded_until": "1900-01-01T00:00:00",
         "reference_loaded": False, "runs": []}

REFERENCE_FILES = {                      # loaded in full, once
    "customers": "olist_customers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}


# ---------------- small functions (these are unit-tested in tests/) ----------------
def read_source(name):
    return pd.read_csv(f"{SOURCE}/{name}", dtype=str, keep_default_na=False, encoding="utf-8-sig")


def filter_new_orders(orders, since, until):
    """Orders purchased after `since` and up to `until`."""
    ts = pd.to_datetime(orders["order_purchase_timestamp"], errors="coerce")
    return orders[(ts > pd.Timestamp(since)) & (ts <= pd.Timestamp(until))]


def add_metadata(df, source, batch_id, ingested_at):
    out = df.copy()
    out["_ingested_at"] = ingested_at
    out["_source"] = source
    out["_batch_id"] = batch_id
    return out


def write_landing(df, table, batch_id, fmt="csv"):
    os.makedirs(f"{LANDING}/{table}", exist_ok=True)
    path = f"{LANDING}/{table}/{table}__{batch_id}.{fmt}"
    if fmt == "csv":
        df.to_csv(path, index=False)
    else:
        df.to_json(path, orient="records", lines=True)   # one JSON object per line
    return path


# ---------------- main run ----------------
def run(until_date):
    cp = json.load(open(CHECKPOINT)) if os.path.exists(CHECKPOINT) else dict(START)
    batch_id = datetime.now().strftime("%Y%m%d%H%M%S") + "_" + uuid.uuid4().hex[:6]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    until = f"{until_date} 23:59:59"
    if pd.Timestamp(until) <= pd.Timestamp(cp["orders_loaded_until"]):
        print(f"Already loaded up to {cp['orders_loaded_until']} - nothing new to load.")
        return
    counts = {}

    # 1. reference tables (first run only)
    if not cp["reference_loaded"]:
        for table, name in REFERENCE_FILES.items():
            df = add_metadata(read_source(name), name, batch_id, now)
            write_landing(df, table, batch_id)
            counts[table] = len(df)
        cp["reference_loaded"] = True

    # 2. new orders and their items, payments and reviews
    orders = filter_new_orders(read_source("olist_orders_dataset.csv"), cp["orders_loaded_until"], until)
    new_ids = set(orders["order_id"])
    related = {
        "orders": (orders, "olist_orders_dataset.csv"),
        "order_items": (read_source("olist_order_items_dataset.csv"), "olist_order_items_dataset.csv"),
        "payments": (read_source("olist_order_payments_dataset.csv"), "olist_order_payments_dataset.csv"),
        "reviews": (read_source("olist_order_reviews_dataset.csv"), "olist_order_reviews_dataset.csv"),
    }
    for table, (df, name) in related.items():
        df = df[df["order_id"].isin(new_ids)]
        if len(df):
            write_landing(add_metadata(df, name, batch_id, now), table, batch_id)
        counts[table] = len(df)

    # 3. stock changes from the REST API
    url = f"{API}/inventory"
    resp = requests.get(url, params={"since": cp["inventory_loaded_until"], "until": until.replace(" ", "T")}, timeout=60)
    resp.raise_for_status()
    inv = pd.DataFrame(resp.json())
    if len(inv):
        write_landing(add_metadata(inv, url, batch_id, now), "inventory", batch_id, fmt="json")
    counts["inventory"] = len(inv)

    # 4. save checkpoint + run log
    cp["orders_loaded_until"] = until
    cp["inventory_loaded_until"] = until.replace(" ", "T")
    cp["runs"].append({"batch_id": batch_id, "ran_at": now, "until": until, "rows": counts})
    json.dump(cp, open(CHECKPOINT, "w"), indent=2)

    os.makedirs("logs", exist_ok=True)
    log_row = pd.DataFrame([{"batch_id": batch_id, "ran_at": now, "until": until, "table": t, "rows": n} for t, n in counts.items()])
    log_row.to_csv("logs/ingestion_log.csv", mode="a", index=False, header=not os.path.exists("logs/ingestion_log.csv"))

    print(f"Batch {batch_id} (data up to {until})")
    for t, n in counts.items():
        print(f"  {t:<22}{n:>8} rows")
    print("Next: upload the landing/ folder to Databricks (see runbook).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--until", help="load data up to this date, e.g. 2017-12-31")
    ap.add_argument("--reset", action="store_true", help="delete the checkpoint and start again")
    args = ap.parse_args()
    if args.reset:
        if os.path.exists(CHECKPOINT):
            os.remove(CHECKPOINT)
        print("Checkpoint reset. (Also empty the landing/ folder if you want a clean start.)")
    elif args.until:
        run(args.until)
    else:
        ap.print_help()
