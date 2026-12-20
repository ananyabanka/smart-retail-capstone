"""
Tests the agent's AI model (Databricks GPT OSS 120B, your own browser sign-in, no API key).
Run from the repo root:
    python -m app.hello_llm
"""

from dotenv import load_dotenv

load_dotenv()

from app.api.agent import MODEL_NAME, _make_llm, _text  # noqa: E402

print("Model:", MODEL_NAME)
print(_text(_make_llm().invoke("Say hello in 5 words").content))
