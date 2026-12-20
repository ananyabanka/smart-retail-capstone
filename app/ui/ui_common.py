"""
ui_common.py - shared look and helpers for every Streamlit page.

Every page calls page_setup() first. It sets the page title, adds the shared styling and
draws the sidebar (brand, who is logged in, system status, footer). API helpers show friendly
errors instead of crashing the page.

Login: Streamlit never checks passwords itself. login_form() sends them to the back end
(POST /auth/login) and keeps the token it gets back in st.session_state (lost when the tab
is closed). api_get / api_post send that token with every request - over HTTP on a laptop,
or in-process on Streamlit Cloud - and page_setup(roles=...) stops a page for anyone who is
not logged in with one of those roles.
"""

import os
import sys
import time
from pathlib import Path

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

# Streamlit Community Cloud: settings come from the app's Secrets box, not .env.
# Copy plain text secrets into environment variables so the back-end code finds them.
try:
    for _k, _v in st.secrets.items():
        if isinstance(_v, (str, int, float, bool)):
            os.environ.setdefault(_k, str(_v))
except Exception:  # no secrets file on a laptop - that's fine
    pass

# The repo root must be importable (app.api..., rag...) when the back end runs in-process.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")
# API_MODE=inprocess -> the screens call the FastAPI back end inside the same program
# (needed on Streamlit Community Cloud, which runs only one program). Default: http.
IN_PROCESS = os.getenv("API_MODE", "http").strip().lower() == "inprocess"
POWER_BI_URL = os.getenv("POWER_BI_URL", "").strip()              # "Open in Power BI" button
POWER_BI_EMBED_URL = os.getenv("POWER_BI_EMBED_URL", "").strip()  # report shown inside the page
APP_NAME = "Smart Retail"
APP_TAGLINE = "Analytics & AI Shopping Assistant"

_CSS = """
<style>
/* tighter top spacing */
.block-container {padding-top: 2rem; padding-bottom: 2rem; max-width: 1200px;}
/* KPI cards */
div[data-testid="stMetric"] {
    background: #F3F6FA; border: 1px solid #E1E7EF; border-radius: 10px;
    padding: 14px 18px;
}
div[data-testid="stMetricLabel"] p {font-size: 0.85rem; color: #5B6577;}
div[data-testid="stMetricValue"] {font-size: 1.55rem;}
/* page header */
.sr-header h1 {margin-bottom: 0.1rem;}
.sr-header p {color: #5B6577; margin-top: 0;}
/* small status pills */
.sr-pill {display:inline-block; padding:2px 10px; border-radius:999px; font-size:0.8rem;
          font-weight:600; margin: 2px 0;}
.sr-ok   {background:#E6F4EA; color:#1E7B34;}
.sr-warn {background:#FFF4E5; color:#9A5B00;}
.sr-bad  {background:#FDECEC; color:#B42318;}
/* footer */
.sr-footer {color:#8A93A3; font-size:0.75rem; margin-top: 1rem;}
</style>
"""


class ApiError(Exception):
    """Raised when the back end can't be reached or returns an error."""


@st.cache_resource(show_spinner=False)
def _in_process_client():
    """The real FastAPI app, called directly (no network) - used when API_MODE=inprocess."""
    os.chdir(ROOT)  # the chatbot cache and documents are relative to the repo root
    from fastapi.testclient import TestClient

    from app.api.main import app

    return TestClient(app, raise_server_exceptions=False)


# ---- login ----------------------------------------------------------------------

def logged_in() -> bool:
    return "token" in st.session_state


def current_role() -> str:
    return st.session_state.get("role", "")


def auth_headers() -> dict:
    return {"Authorization": f"Bearer {st.session_state.get('token', '')}"}


def logout():
    for key in ("token", "role", "name", "my_customer_id", "chat", "customer"):
        st.session_state.pop(key, None)


def login_form():
    """Email + password form. On success the token, name and role go into session_state."""
    with st.form("login"):
        st.markdown("#### Log in")
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log in", type="primary")
    if submitted:
        try:
            r = _send("post", "/auth/login", json={"email": email, "password": password}, timeout=30)
        except ApiError as e:
            st.error(str(e))
            return
        if r.status_code == 200:
            data = r.json()
            st.session_state.token = data["token"]
            st.session_state.role = data["role"]
            st.session_state.name = data["name"] or email
            st.session_state.my_customer_id = data.get("customer_id", "")
            st.rerun()
        else:
            st.error(_detail(r))


# ---- calling the back end -----------------------------------------------------------

def _send(method: str, path: str, timeout: int = 90, **kwargs):
    """One request to the back end: in-process (Streamlit Cloud) or over HTTP (laptop)."""
    if IN_PROCESS:
        return getattr(_in_process_client(), method)(path, **kwargs)
    try:
        return getattr(requests, method)(f"{API_URL}{path}", timeout=timeout, **kwargs)
    except requests.RequestException as e:
        raise ApiError("The back end is not reachable. Is uvicorn running?") from e


def _check(r):
    """Turn an error response into ApiError. 401 = login missing or expired -> log out."""
    if r.status_code == 401:
        logout()
        st.warning("Your login has expired. Please log in again on the Home page.")
        st.stop()
    if r.status_code >= 400:
        raise ApiError(_detail(r))
    return r.json()


def api_get(path: str, params: dict | None = None, timeout: int = 90):
    return _check(_send("get", path, timeout, params=params, headers=auth_headers()))


def api_post(path: str, payload: dict, timeout: int = 180):
    return _check(_send("post", path, timeout, json=payload, headers=auth_headers()))


def _detail(r) -> str:
    try:
        return r.json().get("detail", f"Error {r.status_code}")
    except ValueError:
        return f"Error {r.status_code}"


@st.cache_data(ttl=30, show_spinner=False)
def system_status() -> dict:
    """Back end + Databricks health, refreshed at most every 30 seconds."""
    start = time.time()
    try:
        data = _send("get", "/health", 60).json()  # open endpoint: no login needed
        data["latency_ms"] = int((time.time() - start) * 1000)
        return data
    except Exception:
        return {"status": "down", "databricks": "unknown", "latency_ms": None}


def _pill(label: str, state: str) -> str:
    css = {"ok": "sr-ok", "error": "sr-bad", "down": "sr-bad"}.get(state, "sr-warn")
    text = {"ok": "Online", "error": "Error", "down": "Offline"}.get(state, "Unknown")
    return f"{label}: <span class='sr-pill {css}'>{text}</span>"


def page_setup(title: str, subtitle: str, icon: str = "🛒", roles: tuple[str, ...] | None = None):
    """roles=None: page open to everyone (Home shows the login form itself).
    roles=("admin", ...): only those roles may see the page."""
    st.set_page_config(page_title=f"{title} · {APP_NAME}", page_icon=icon, layout="wide")
    st.markdown(_CSS, unsafe_allow_html=True)

    with st.sidebar:
        st.markdown(f"### {icon} {APP_NAME}")
        st.caption(APP_TAGLINE)
        st.divider()
        if logged_in():
            st.markdown(f"Logged in as **{st.session_state.name}**")
            st.caption(f"Role: {current_role()}")
            if st.button("Log out", width="stretch"):
                logout()
                st.rerun()
            st.divider()
        st.markdown("**System status**")
        s = system_status()
        st.markdown(_pill("Back end", s.get("status", "down")), unsafe_allow_html=True)
        st.markdown(_pill("Databricks", s.get("databricks", "unknown")), unsafe_allow_html=True)
        if s.get("latency_ms") is not None:
            st.caption(f"Response time: {s['latency_ms']} ms")
        if st.button("Refresh status", width="stretch"):
            system_status.clear()
            st.rerun()
        st.divider()
        st.markdown(
            "<div class='sr-footer'>Capstone Project 01 · Data: Olist Gold tables (Databricks)"
            "<br>AI: Databricks GPT OSS 120B via LangGraph</div>",
            unsafe_allow_html=True,
        )

    st.markdown(f"<div class='sr-header'><h1>{title}</h1><p>{subtitle}</p></div>",
                unsafe_allow_html=True)

    if roles:
        if not logged_in():
            st.warning("Please log in on the **Home** page first.")
            st.stop()
        if current_role() not in roles:
            st.error(f"Your role ({current_role()}) cannot open this page.")
            st.stop()


def brl(value) -> str:
    """Format a number as Brazilian reais, e.g. R$ 1,234.50."""
    try:
        return f"R$ {float(value):,.2f}"
    except (TypeError, ValueError):
        return "–"


def brl_compact(value) -> str:
    """Big amounts in a short form for KPI cards, e.g. R$ 13.59 M."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "–"
    if abs(v) >= 1_000_000:
        return f"R$ {v / 1_000_000:,.2f} M"
    if abs(v) >= 10_000:
        return f"R$ {v / 1_000:,.1f} K"
    return brl(v)


def short_id(value: str, n: int = 8) -> str:
    """Long IDs are hard to read: show the first and last characters."""
    value = str(value or "")
    return value if len(value) <= 2 * n else f"{value[:n]}…{value[-4:]}"
