"""
STEP P1-6  |  Platform: your laptop / VM (FastAPI)

A tiny REST API that plays the shop's stock system.
Start it (leave this terminal open):   uvicorn stock_api.main:app --port 8001
Try it in a browser:                   http://localhost:8001/inventory?since=1900-01-01T00:00:00&until=2017-12-31T23:59:59
"""
import pandas as pd
from fastapi import FastAPI

app = FastAPI(title="Stock API")
inventory = pd.read_json("data/source/inventory.json", dtype={"product_id": str})
inventory["updated_at"] = pd.to_datetime(inventory["updated_at"])


@app.get("/health")
def health():
    return {"status": "ok", "rows": int(len(inventory))}


@app.get("/inventory")
def get_inventory(since: str = "1900-01-01T00:00:00", until: str = "2100-01-01T00:00:00"):
    """Stock records changed after `since` and up to `until`."""
    rows = inventory[(inventory["updated_at"] > pd.Timestamp(since)) & (inventory["updated_at"] <= pd.Timestamp(until))].copy()
    rows["updated_at"] = rows["updated_at"].dt.strftime("%Y-%m-%dT%H:%M:%S")
    return rows.to_dict(orient="records")
