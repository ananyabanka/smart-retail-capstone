"""
auth.py - simple email + password login with roles.

How it works (in plain words):
1. The admin lists the team's email ids and roles in app/users.json (git-ignored).
   Passwords are never stored, only a salted hash (python -m app.add_user makes it).
   On Streamlit Community Cloud there is no users.json: the same list goes into the app's
   Secrets as USERS_JSON (python -m app.add_user --secrets prints it for you).
2. POST /auth/login checks the email and password and returns a "token":
   a small signed note that says "this is <email>, role <role>, valid until <time>".
   It is signed with AUTH_SECRET from .env, so nobody can change the role inside it.
3. Every protected endpoint reads the token from the "Authorization: Bearer <token>" header
   and checks the role with require_role(...).

Only the Python standard library is used (hashlib, hmac, base64, json) - no new packages.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

load_dotenv()

ROLES = ("admin", "analyst", "customer")
TOKEN_HOURS = 8
ITERATIONS = 200_000

_bearer = HTTPBearer(auto_error=False)


# ---------- passwords ----------

def hash_password(password: str) -> str:
    """Salted PBKDF2 hash, stored as 'pbkdf2$<iterations>$<salt>$<hash>'."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
    return f"pbkdf2${ITERATIONS}${salt}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt, expected = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, AttributeError):
        return False


# ---------- the user list ----------

def users_file() -> Path:
    return Path(os.getenv("USERS_FILE", "app/users.json"))


def load_users() -> dict:
    """Returns {email_lowercase: user_dict}. Read on every login so edits apply without a restart.

    USERS_JSON (Streamlit Cloud Secrets) wins; otherwise app/users.json (laptop)."""
    text = os.getenv("USERS_JSON", "").strip()
    if not text:
        path = users_file()
        if not path.exists():
            return {}
        text = path.read_text(encoding="utf-8")
    users = json.loads(text)
    return {u["email"].strip().lower(): u for u in users}


def find_user(email: str, password: str):
    """The user dict if email + password are right, else None."""
    user = load_users().get((email or "").strip().lower())
    if user and user.get("role") in ROLES and check_password(password or "", user.get("password_hash", "")):
        return user
    return None


# ---------- tokens ----------

def _secret() -> bytes:
    secret = os.getenv("AUTH_SECRET", "")
    if len(secret) < 16:
        raise RuntimeError("AUTH_SECRET in .env is missing or too short (use 32+ random characters)")
    return secret.encode()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_token(user: dict) -> str:
    payload = {
        "email": user["email"].strip().lower(),
        "name": user.get("name", ""),
        "role": user["role"],
        "customer_id": user.get("customer_id", ""),
        "exp": int(time.time()) + TOKEN_HOURS * 3600,
    }
    body = _b64(json.dumps(payload).encode())
    sig = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str):
    """The payload dict if the token is genuine and not expired, else None."""
    try:
        body, sig = token.split(".")
        good_sig = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good_sig):
            return None
        payload = json.loads(_unb64(body))
        return payload if payload["exp"] > time.time() else None
    except (ValueError, KeyError, json.JSONDecodeError):
        return None


# ---------- FastAPI dependencies ----------

def current_user(creds: HTTPAuthorizationCredentials = Depends(_bearer)) -> dict:
    if creds is None:
        raise HTTPException(401, "Please log in first.")
    user = read_token(creds.credentials)
    if user is None:
        raise HTTPException(401, "Your login has expired. Please log in again.")
    return user


def require_role(*roles: str):
    """Use as: user: dict = Depends(require_role("admin", "analyst"))"""

    def check(user: dict = Depends(current_user)) -> dict:
        if user["role"] not in roles:
            raise HTTPException(403, "Your role is not allowed to use this.")
        return user

    return check
