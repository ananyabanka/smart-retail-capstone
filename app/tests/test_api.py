"""API tests - Databricks and the LLM are replaced by fakes, so no network or secrets needed."""

import pytest
from fastapi.testclient import TestClient

from app.api import auth, main, tools

client = TestClient(main.app)
GOOD_ID = "a" * 32


@pytest.fixture(autouse=True)
def test_secret(monkeypatch):
    """A made-up signing secret, only for tests."""
    monkeypatch.setenv("AUTH_SECRET", "test-secret-only-for-pytest-123456")


def login_as(role, customer_id=""):
    """Headers with a valid token for this role (skips the password step)."""
    token = auth.make_token({"email": f"{role}@test.com", "role": role, "customer_id": customer_id})
    return {"Authorization": f"Bearer {token}"}


def test_health(monkeypatch):
    monkeypatch.setattr(main, "run_query", lambda q, p=None: [{"ok": 1}])
    assert client.get("/health").json() == {"status": "ok", "databricks": "ok"}


def test_search_returns_list(monkeypatch):
    monkeypatch.setattr(
        tools, "run_query", lambda q, p=None: [{"product_id": "p1", "category": "health_beauty"}]
    )
    r = client.get("/products/search", params={"category": "health"}, headers=login_as("customer"))
    assert r.status_code == 200
    assert r.json()[0]["category"] == "health_beauty"


def test_bad_customer_id_rejected():
    r = client.post("/assistant/ask", json={"customer_id": "x; DROP TABLE", "question": "hi"},
                    headers=login_as("admin"))
    assert r.status_code == 400


def test_assistant_with_fake_agent(monkeypatch):
    monkeypatch.setattr(main, "ask", lambda cid, q: {"answer": "ok", "tools_used": []})
    r = client.post("/assistant/ask", json={"customer_id": GOOD_ID, "question": "hi"},
                    headers=login_as("admin"))
    assert r.json()["answer"] == "ok"


def test_customer_profile_only_for_that_customer(monkeypatch):
    calls = []

    def fake_run_query(query, params=None):
        calls.append(params)
        if "segment_name" in query:
            return [{"segment_name": "Loyal big spenders"}]
        return [{"customer_unique_id": params["cid"], "num_orders": 3, "total_spend": 120.5}]

    monkeypatch.setattr(tools, "run_query", fake_run_query)
    r = client.get(f"/customers/{GOOD_ID}/profile", headers=login_as("customer", customer_id=GOOD_ID))
    assert r.status_code == 200
    assert r.json()["segment"] == "Loyal big spenders"
    assert all(p == {"cid": GOOD_ID} for p in calls)


def test_customer_profile_rejects_bad_id():
    assert client.get("/customers/not-an-id/profile", headers=login_as("admin")).status_code == 400


def test_customer_cannot_see_someone_elses_profile():
    r = client.get(f"/customers/{'c' * 32}/profile", headers=login_as("customer", customer_id=GOOD_ID))
    assert r.status_code == 403


def test_analyst_cannot_see_profiles_or_demo_customers():
    assert client.get(f"/customers/{GOOD_ID}/profile", headers=login_as("analyst")).status_code == 403
    assert client.get("/customers/demo", headers=login_as("analyst")).status_code == 403


# ---------- login and roles ----------

def test_no_token_is_401():
    assert client.get("/products/search", params={"category": "x"}).status_code == 401
    assert client.get("/analytics/summary").status_code == 401


def test_fake_or_changed_token_is_401():
    good = login_as("analyst")["Authorization"]
    body, sig = good.removeprefix("Bearer ").split(".")
    assert client.get("/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {body}.{sig[:-2]}xx"}).status_code == 401


def test_customer_cannot_open_analytics():
    assert client.get("/analytics/summary", headers=login_as("customer")).status_code == 403


def test_analyst_cannot_use_assistant():
    r = client.post("/assistant/ask", json={"customer_id": GOOD_ID, "question": "hi"},
                    headers=login_as("analyst"))
    assert r.status_code == 403


def test_customer_always_asks_as_themselves(monkeypatch):
    """Customer isolation: the ID in the request body is ignored for customers."""
    seen = []
    monkeypatch.setattr(main, "ask", lambda cid, q: seen.append(cid) or {"answer": "ok", "tools_used": []})
    mine, someone_else = "b" * 32, "c" * 32
    r = client.post("/assistant/ask", json={"customer_id": someone_else, "question": "my orders"},
                    headers=login_as("customer", customer_id=mine))
    assert r.status_code == 200
    assert seen == [mine]


def test_login_with_users_file(monkeypatch, tmp_path):
    users = tmp_path / "users.json"
    users.write_text(
        '[{"email": "Asha@Team.com", "name": "Asha", "role": "analyst", "customer_id": "", '
        f'"password_hash": "{auth.hash_password("right-password")}"}}]'
    )
    monkeypatch.setenv("USERS_FILE", str(users))

    bad = client.post("/auth/login", json={"email": "asha@team.com", "password": "wrong"})
    assert bad.status_code == 401

    ok = client.post("/auth/login", json={"email": "asha@team.com", "password": "right-password"})
    assert ok.status_code == 200 and ok.json()["role"] == "analyst"

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {ok.json()['token']}"})
    assert me.json()["email"] == "asha@team.com"


def test_users_list_is_admin_only_and_has_no_hashes(monkeypatch, tmp_path):
    users = tmp_path / "users.json"
    users.write_text('[{"email": "a@t.com", "role": "admin", "password_hash": "pbkdf2$1$00$00"}]')
    monkeypatch.setenv("USERS_FILE", str(users))
    assert client.get("/auth/users", headers=login_as("analyst")).status_code == 403
    r = client.get("/auth/users", headers=login_as("admin"))
    assert r.json() == [{"email": "a@t.com", "name": "", "role": "admin"}]


def test_login_with_users_from_secrets(monkeypatch, tmp_path):
    """Streamlit Cloud: the user list comes from the USERS_JSON secret, not a file."""
    users = (f'[{{"email": "adithyapersonal04@gmail.com", "role": "admin", '
             f'"password_hash": "{auth.hash_password("cloud-password")}"}}]')
    monkeypatch.setenv("USERS_JSON", users)
    monkeypatch.setenv("USERS_FILE", str(tmp_path / "missing.json"))
    ok = client.post("/auth/login", json={"email": "AdithyaPersonal04@gmail.com", "password": "cloud-password"})
    assert ok.status_code == 200 and ok.json()["role"] == "admin"
