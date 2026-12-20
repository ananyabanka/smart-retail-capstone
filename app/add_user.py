"""
add_user.py - the admin tool: add or update a person who may log in to the app.

Run from the repo root:
    python -m app.add_user
or give the email and role straight away (it then asks only for name and password):
    python -m app.add_user adithyapersonal04@gmail.com admin

For Streamlit Community Cloud (no users.json there), print the list as a Secrets line:
    python -m app.add_user --secrets
and paste the output into the app's Secrets box (Settings -> Secrets).

It asks for email, name, role and a password (typed hidden), then saves the user in
app/users.json with a salted HASH of the password (the password itself is never saved).
Run it again with the same email to change someone's role or password.
To remove someone, delete their entry from app/users.json.

Roles:
    admin    - everything (all pages, can test the assistant as any demo customer)
    analyst  - Search + Analytics
    customer - Search + Assistant, only for their own customer_unique_id
"""

import getpass
import json
import sys

from app.api.auth import ROLES, hash_password, users_file
from app.api.safety import valid_customer_id


def print_secrets_line(users):
    """The user list as ONE line for the Streamlit Cloud Secrets box (TOML)."""
    text = json.dumps(users, separators=(",", ":"))
    print("# Paste this line into Streamlit Cloud -> your app -> Settings -> Secrets:")
    print(f"USERS_JSON = '''{text}'''")


def main():
    path = users_file()
    users = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if sys.argv[1:] == ["--secrets"]:
        if not users:
            print(f"No users in {path} yet. Add them first: python -m app.add_user")
        else:
            print_secrets_line(users)
        return

    args = sys.argv[1:]
    email = (args[0] if args else input("Email: ")).strip().lower()
    if "@" not in email:
        print("That does not look like an email.")
        return
    name = input("Name: ").strip()
    role = (args[1] if len(args) > 1 else input(f"Role {ROLES}: ")).strip().lower()
    if role not in ROLES:
        print(f"Role must be one of {ROLES}.")
        return

    customer_id = ""
    if role == "customer":
        customer_id = input("Their customer_unique_id (32 hex characters): ").strip()
        if not valid_customer_id(customer_id):
            print("Not a valid customer_unique_id. Copy one from the customer_analytics table.")
            return

    password = getpass.getpass("Password (hidden, min 8 characters): ")
    if len(password) < 8:
        print("Password too short.")
        return
    if password != getpass.getpass("Type it again: "):
        print("Passwords do not match.")
        return

    users = [u for u in users if u["email"].strip().lower() != email]  # replace if already there
    users.append({"email": email, "name": name, "role": role,
                  "customer_id": customer_id, "password_hash": hash_password(password)})
    path.write_text(json.dumps(users, indent=2), encoding="utf-8")
    print(f"Saved {email} as {role} in {path}. ({len(users)} users in total)")


if __name__ == "__main__":
    main()
