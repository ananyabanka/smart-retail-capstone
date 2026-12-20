"""Tool tests - Databricks is replaced by a fake run_query, so no network or secrets needed."""

from app.api import tools

CUSTOMER = "a" * 32  # a fake 32-character customer ID


def test_my_orders_only_asks_for_this_customer(monkeypatch):
    calls = []

    def fake_run_query(query, params=None):
        calls.append((query, params))
        return [{"customer_unique_id": params["cid"], "num_orders": 2}]

    monkeypatch.setattr(tools, "run_query", fake_run_query)
    rows = tools.my_orders(CUSTOMER)

    assert "WHERE customer_unique_id = :cid" in calls[0][0]
    assert calls[0][1] == {"cid": CUSTOMER}
    assert rows[0]["customer_unique_id"] == CUSTOMER


def test_user_text_never_goes_into_the_sql(monkeypatch):
    calls = []
    monkeypatch.setattr(tools, "run_query", lambda q, p=None: calls.append((q, p)) or [])

    tools.search_products("x'; DROP TABLE t; --")

    assert "DROP" not in calls[0][0]          # not in the SQL text
    assert "DROP" in calls[0][1]["pattern"]   # only in the safe parameter


def test_service_principal_login_is_used_when_set(monkeypatch):
    """On Streamlit Cloud there is no browser, so a service principal must be used."""
    from app.api import data_access

    seen = {}
    monkeypatch.setenv("DATABRICKS_SERVER_HOSTNAME", "dbc-test.cloud.databricks.com")
    monkeypatch.setenv("DATABRICKS_HTTP_PATH", "/sql/1.0/warehouses/abc")
    monkeypatch.setenv("DATABRICKS_CLIENT_ID", "sp-id")
    monkeypatch.setenv("DATABRICKS_CLIENT_SECRET", "sp-secret")
    monkeypatch.setattr(data_access.sql, "connect", lambda **kw: seen.update(kw) or "conn")
    data_access._connection.cache_clear()
    assert data_access._connection() == "conn"
    assert "credentials_provider" in seen and "auth_type" not in seen and "access_token" not in seen
    data_access._connection.cache_clear()
