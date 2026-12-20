"""
Checks Person 4's FAQ chatbot on its own (uses the real Databricks model endpoints).
Run from the repo root:
    python -m app.try_chatbot
Needs the rag/ folder (Person 4's chatbot.py + documents/) in the repo root.
A browser sign-in may open the first time.
"""

import logging

from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO)  # show the real error in the terminal if the chatbot fails

from app.api import tools  # noqa: E402

for q in [
    "Can I return a damaged item?",
    "How long does delivery take?",
    "Who won the cricket match?",  # not in the documents -> should say it doesn't know
]:
    print(q, "->", tools.return_policy(q), "\n")
