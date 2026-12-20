"""
data_access.py - the ONLY file in the app that talks to Databricks.

Every tool in tools.py calls run_query(). If the team ever moves the Gold
tables to Snowflake or to CSV files, only this file needs to change.

How it logs in to Databricks:
  * If DATABRICKS_TOKEN is set in .env  -> uses that personal access token.
  * If DATABRICKS_TOKEN is NOT set      -> opens a browser sign-in (OAuth).
    You sign in once with your own Databricks account each time the program starts.

Needs in .env (repo root):
  DATABRICKS_SERVER_HOSTNAME=adb-1234567890.7.azuredatabricks.net   (no https://)
  DATABRICKS_HTTP_PATH=/sql/1.0/warehouses/abc123
  GOLD_SCHEMA=workspace.gold                                         (catalog.schema)
  DATABRICKS_TOKEN=...                                               (optional)
  DATABRICKS_AUTH_TYPE=databricks-oauth                              (optional; azure-oauth on some Azure workspaces)
"""

import logging
import os
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache

from databricks import sql
from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger("app.data")

# Prefix for every Gold table, e.g. "workspace.gold" -> workspace.gold.sales_summary
GOLD = os.getenv("GOLD_SCHEMA", "workspace.gold")

# Browser sign-in type for the SQL connector, read ONCE when the app starts.
# (The FAQ chatbot changes DATABRICKS_AUTH_TYPE to "external-browser" later for
# the Databricks SDK, which uses a different name for the same browser sign-in.)
SQL_AUTH_TYPE = os.getenv("DATABRICKS_AUTH_TYPE") or "databricks-oauth"
if SQL_AUTH_TYPE == "external-browser":
    SQL_AUTH_TYPE = "databricks-oauth"


def _clean(value):
    """Turn dates and decimals into simple values the API and the LLM can read."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


@lru_cache(maxsize=1)
def _connection():
    """Open ONE Databricks connection and reuse it for every query."""
    token = os.getenv("DATABRICKS_TOKEN")
    if os.getenv("DATABRICKS_CLIENT_ID") and os.getenv("DATABRICKS_CLIENT_SECRET"):
        # Service principal (for a hosted app, e.g. Streamlit Community Cloud - no browser there)
        from databricks.sdk.core import Config, oauth_service_principal

        def _provider():
            return oauth_service_principal(Config(
                host=f"https://{os.environ['DATABRICKS_SERVER_HOSTNAME']}",
                client_id=os.environ["DATABRICKS_CLIENT_ID"],
                client_secret=os.environ["DATABRICKS_CLIENT_SECRET"],
                auth_type="oauth-m2m",
            ))

        login = {"credentials_provider": _provider}
        log.info("Connecting to Databricks with a service principal")
    elif token:
        login = {"access_token": token}
        log.info("Connecting to Databricks with a personal access token")
    else:
        # browser sign-in; on some Azure workspaces set DATABRICKS_AUTH_TYPE=azure-oauth in .env
        login = {"auth_type": SQL_AUTH_TYPE}
        log.info("Connecting to Databricks with browser sign-in (OAuth)")

    return sql.connect(
        server_hostname=os.environ["DATABRICKS_SERVER_HOSTNAME"],
        http_path=os.environ["DATABRICKS_HTTP_PATH"],
        **login,
    )


def _execute(query: str, params: dict) -> list[dict]:
    with _connection().cursor() as cur:
        cur.execute(query, params)
        columns = [c[0] for c in cur.description]
        return [{col: _clean(v) for col, v in zip(columns, row)} for row in cur.fetchall()]


def run_query(query: str, params: dict | None = None) -> list[dict]:
    """
    Run a read-only SQL query on Databricks and return a list of rows as dicts.

    Put user values in the SQL as :name and pass them in params, e.g.
        run_query(f"SELECT * FROM {GOLD}.customer_analytics WHERE customer_unique_id = :cid",
                  {"cid": customer_id})
    Never paste user text into the SQL string itself.
    """
    params = params or {}
    try:
        return _execute(query, params)
    except Exception:
        # The connection may have timed out (e.g. warehouse went to sleep).
        # Throw it away, open a fresh one and try ONE more time.
        log.warning("Databricks query failed - reconnecting and retrying once")
        _connection.cache_clear()
        return _execute(query, params)
