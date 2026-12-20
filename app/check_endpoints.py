"""
Checks that the two RAG models can be used from THIS laptop with YOUR Databricks sign-in.

Run from the repo root:
    python -m app.check_endpoints

Needs in .env:
    DATABRICKS_HOST=https://<your workspace address>
    RAG_CHAT_ENDPOINT=databricks-gpt-oss-120b
    RAG_EMBED_ENDPOINT=databricks-gte-large-en
"""

import os

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import ChatMessage, ChatMessageRole
from dotenv import load_dotenv

load_dotenv()

HOST = os.environ["DATABRICKS_HOST"]
CHAT = os.getenv("RAG_CHAT_ENDPOINT", "databricks-gpt-oss-120b")
EMBED = os.getenv("RAG_EMBED_ENDPOINT", "databricks-gte-large-en")

print(f"Workspace: {HOST}")
w = WorkspaceClient(host=HOST, auth_type="external-browser")  # opens a browser sign-in
print(f"Signed in as: {w.current_user.me().user_name}\n")

# 1) Chat model
try:
    r = w.serving_endpoints.query(
        name=CHAT,
        messages=[ChatMessage(role=ChatMessageRole.USER, content="Say hello in 5 words")],
        max_tokens=50,
    )
    print(f"[OK]   Chat model '{CHAT}' answered: {r.choices[0].message.content!r}")
except Exception as e:
    print(f"[FAIL] Chat model '{CHAT}': {str(e)[:300]}")

# 2) Embeddings model
try:
    r = w.serving_endpoints.query(name=EMBED, input=["Can I return a damaged item?"])
    print(f"[OK]   Embeddings model '{EMBED}' returned a vector of length {len(r.data[0].embedding)}")
except Exception as e:
    print(f"[FAIL] Embeddings model '{EMBED}': {str(e)[:300]}")
