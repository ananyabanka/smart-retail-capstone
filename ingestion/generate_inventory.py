"""
STEP P1-5  |  Platform: your laptop / VM (Python)

Olist has no stock data, so we generate it.
Two snapshots are created so the stock API can show "only new changes":
  - snapshot 1 (2017-12-31): stock for every product
  - snapshot 2 (2018-08-31): new stock levels for 30% of products

Output: data/source/inventory.json
Run:    python ingestion/generate_inventory.py
"""
import numpy as np
import pandas as pd

rng = np.random.default_rng(42)
products = pd.read_csv("data/olist/olist_products_dataset.csv", dtype=str, encoding="utf-8-sig")
ids = products["product_id"].to_numpy()

snap1 = pd.DataFrame({
    "product_id": ids,
    "stock_on_hand": rng.integers(0, 200, len(ids)),
    "reorder_level": rng.integers(10, 40, len(ids)),
    "warehouse": rng.choice(["SP-01", "RJ-01", "MG-01"], len(ids)),
    "updated_at": "2017-12-31T00:00:00",
})
changed = snap1.sample(frac=0.30, random_state=1).copy()
changed["stock_on_hand"] = rng.integers(0, 200, len(changed))
changed["updated_at"] = "2018-08-31T00:00:00"

inventory = pd.concat([snap1, changed], ignore_index=True)
inventory.to_json("data/source/inventory.json", orient="records", indent=0)
print(f"Wrote {len(inventory)} inventory rows ({len(snap1)} in snapshot 1, {len(changed)} in snapshot 2)")
