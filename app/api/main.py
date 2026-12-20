"""
main.py - the FastAPI back end.

Run from the repo root:
    uvicorn app.api.main:app --reload
Then open http://127.0.0.1:8000/docs
"""

import logging
import time

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from app.api import tools
from app.api.agent import ask
from app.api.auth import current_user, find_user, load_users, make_token, require_role
from app.api.data_access import run_query
from app.api.safety import valid_customer_id

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    handlers=[logging.FileHandler("app.log"), logging.StreamHandler()],
)
log = logging.getLogger("app")

app = FastAPI(title="Smart Retail API")


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log every request: method, path, status code and how long it took."""
    start = time.time()
    response = await call_next(request)
    ms = int((time.time() - start) * 1000)
    log.info("%s %s %s %dms", request.method, request.url.path, response.status_code, ms)
    return response


class AskRequest(BaseModel):
    question: str
    # Only used when an admin tests the assistant as a demo customer.
    # A logged-in customer always gets the customer_id from their own login.
    customer_id: str = ""


class LoginRequest(BaseModel):
    email: str
    password: str


# Who may use what (roles come from app/users.json):
#   admin    -> everything
#   analyst  -> search, stock, analytics
#   customer -> search, stock, the assistant and profile (only for their own customer_id)
ANY_USER = require_role("admin", "analyst", "customer")


def allowed_customer_id(user: dict, requested: str) -> str:
    """Customer isolation: a customer is always themselves; an admin may pick a demo customer."""
    return user["customer_id"] if user["role"] == "customer" else requested


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.get("/health")
def health():
    try:
        run_query("SELECT 1 AS ok")
        return {"status": "ok", "databricks": "ok"}
    except Exception:
        log.exception("Databricks health check failed")
        return {"status": "ok", "databricks": "error"}


@app.post("/auth/login")
def login(req: LoginRequest):
    try:
        user = find_user(req.email, req.password)
        if user is None:
            log.info("login failed")  # never log the email or password
            raise HTTPException(401, "Wrong email or password.")
        log.info("login ok role=%s", user["role"])
        return {"token": make_token(user), "name": user.get("name", ""), "role": user["role"],
                "customer_id": user.get("customer_id", "")}
    except HTTPException:
        raise
    except Exception:
        log.exception("login error")
        raise HTTPException(500, "Login is not working right now. Please tell the admin.")


@app.get("/auth/me")
def me(user: dict = Depends(current_user)):
    return {"email": user["email"], "name": user["name"], "role": user["role"]}


@app.get("/auth/users")
def list_users(user: dict = Depends(require_role("admin"))):
    """Admin only: who can log in, and with which role (no password hashes)."""
    return [{"email": e, "name": u.get("name", ""), "role": u.get("role", "")}
            for e, u in load_users().items()]


@app.get("/customers/demo")
def demo_customers(user: dict = Depends(require_role("admin"))):
    return tools.demo_customers()


@app.get("/customers/{customer_id}/profile")
def customer_profile(customer_id: str, user: dict = Depends(require_role("admin", "customer"))):
    if user["role"] == "customer" and customer_id != user["customer_id"]:
        raise HTTPException(403, "You can only see your own profile.")
    if not valid_customer_id(customer_id):
        raise HTTPException(400, "Invalid customer ID")
    return tools.customer_profile(customer_id)


@app.get("/products/search")
def search(category: str, user: dict = Depends(ANY_USER)):
    return tools.search_products(category)


@app.get("/stock/{product_id}")
def stock(product_id: str, user: dict = Depends(ANY_USER)):
    return tools.check_stock(product_id)


@app.get("/analytics/summary")
def analytics(user: dict = Depends(require_role("admin", "analyst"))):
    return tools.analytics_summary()


@app.post("/assistant/ask")
def assistant(req: AskRequest, user: dict = Depends(require_role("admin", "customer"))):
    customer_id = allowed_customer_id(user, req.customer_id)
    if not valid_customer_id(customer_id):
        raise HTTPException(400, "Invalid customer ID")
    try:
        start = time.time()
        result = ask(customer_id, req.question)
        log.info("assistant tools_used=%s took=%.1fs", result["tools_used"], time.time() - start)
        result.setdefault("sources", [])
        return result
    except Exception:
        log.exception("assistant failed")
        raise HTTPException(500, "Sorry, something went wrong. Please try again.")
