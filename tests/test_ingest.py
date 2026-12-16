"""Unit tests for the ingestion helpers. Run from the project folder:  pytest -q"""
import pandas as pd
from ingestion.ingest import add_metadata, filter_new_orders


def sample_orders():
    return pd.DataFrame({
        "order_id": ["a", "b", "c"],
        "order_purchase_timestamp": ["2017-06-01 10:00:00", "2017-12-31 23:00:00", "2018-03-01 09:00:00"],
    })


def test_first_batch_takes_orders_up_to_cutoff():
    out = filter_new_orders(sample_orders(), "1900-01-01 00:00:00", "2017-12-31 23:59:59")
    assert list(out["order_id"]) == ["a", "b"]


def test_second_batch_takes_only_newer_orders():
    out = filter_new_orders(sample_orders(), "2017-12-31 23:59:59", "2018-12-31 23:59:59")
    assert list(out["order_id"]) == ["c"]


def test_metadata_columns_added():
    out = add_metadata(sample_orders(), "orders.csv", "batch1", "2026-12-15T10:00:00+00:00")
    assert {"_ingested_at", "_source", "_batch_id"} <= set(out.columns)
    assert (out["_batch_id"] == "batch1").all()
