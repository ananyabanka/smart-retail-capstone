"""
tools.py - the read-only functions the AI agent (and the API) use.

Every function only runs SELECT queries on the Gold tables through run_query().
User values always go in as :name parameters - never pasted into the SQL.
"""

import hashlib
import json
import logging
import os
import time

from app.api.data_access import GOLD, run_query

log = logging.getLogger("app.tools")


def search_products(category: str, max_results: int = 5) -> list[dict]:
    """Best-selling products whose category contains the given word."""
    n = min(int(max_results), 10)
    return run_query(
        f"""SELECT product_id, category, units_sold, revenue, avg_rating, num_reviews
            FROM {GOLD}.product_performance
            WHERE lower(category) LIKE lower(:pattern)
            ORDER BY units_sold DESC
            LIMIT {n}""",
        {"pattern": f"%{category}%"},
    )


def check_stock(product_id: str) -> list[dict]:
    """Stock for one product, one row per warehouse."""
    return run_query(
        f"""SELECT product_id, category, warehouse, stock_on_hand, reorder_level,
                   days_of_cover, low_stock_flag, updated_ts
            FROM {GOLD}.inventory_summary
            WHERE product_id = :pid
            LIMIT 10""",
        {"pid": product_id},
    )


def my_orders(customer_id: str) -> list[dict]:
    """Order summary for ONE customer only."""
    return run_query(
        f"""SELECT customer_unique_id, state, num_orders, total_spend, avg_order_value,
                   first_order, last_order, recency_days, avg_review_score
            FROM {GOLD}.customer_analytics
            WHERE customer_unique_id = :cid
            LIMIT 1""",
        {"cid": customer_id},
    )


def recommend(customer_id: str, max_results: int = 5) -> dict:
    """Customer's segment + top-rated products that are not low on stock."""
    seg = run_query(
        f"""SELECT segment_name FROM {GOLD}.customer_segments
            WHERE customer_unique_id = :cid
            LIMIT 1""",
        {"cid": customer_id},
    )
    n = min(int(max_results), 10)
    products = run_query(
        f"""SELECT product_id, category, avg_rating, num_reviews, units_sold
            FROM {GOLD}.product_performance
            WHERE num_reviews >= 10
              AND product_id IN (SELECT product_id FROM {GOLD}.inventory_summary
                                 WHERE low_stock_flag = false)
            ORDER BY avg_rating DESC, units_sold DESC
            LIMIT {n}"""
    )
    return {"segment": seg[0]["segment_name"] if seg else "unknown", "products": products}


FAQ_DOWN = ("Sorry, I can't reach the shop's policy documents right now. "
            "Please try again in a minute.")


def _chatbot():
    """Load Person 4's RAG chatbot (rag/chatbot.py in the repo root).

    It is imported here, not at the top of the file, so the tests and the rest
    of the app still work on a laptop that doesn't have the chatbot's packages.
    """
    # Person 4's chatbot calls the Databricks embedding + chat models through the
    # Databricks SDK. The SDK wants the hostname WITH https:// and calls browser
    # sign-in "external-browser" (the SQL connector calls it "databricks-oauth").
    host = os.getenv("DATABRICKS_SERVER_HOSTNAME", "")
    os.environ.setdefault("DATABRICKS_HOST", f"https://{host}")
    if os.getenv("DATABRICKS_CLIENT_ID") and os.getenv("DATABRICKS_CLIENT_SECRET"):
        os.environ["DATABRICKS_AUTH_TYPE"] = "oauth-m2m"
    elif not os.getenv("DATABRICKS_TOKEN"):
        os.environ["DATABRICKS_AUTH_TYPE"] = "external-browser"

    import rag.chatbot as cb

    _text_only_answers(cb)
    return cb.answer_question


EMBED_CACHE = os.path.join("rag_cache", "embeddings.json")  # repo root; safe to commit (no secrets)


def _load_cache() -> dict:
    try:
        with open(EMBED_CACHE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def _save_cache(cache: dict) -> None:
    os.makedirs(os.path.dirname(EMBED_CACHE), exist_ok=True)
    with open(EMBED_CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f)


def _text_only_answers(cb):
    """Make Person 4's chatbot work well on Databricks Free Edition.

    - Calls the models the same way check_endpoints does (Databricks SDK, our browser sign-in).
    - Embeddings: small batches with pauses, waits and retries when the Free Edition rate limit
      (REQUEST_LIMIT_EXCEEDED) is hit, and saves every vector in rag_cache/embeddings.json, so each
      document is embedded only ONCE - later runs and the demo don't call the model for them again.
    - Chat: keeps only the text from reasoning models such as databricks-gpt-oss-120b.

    Person 4's file is not changed: this only swaps its embed() and chat() at run time.
    """
    if getattr(cb, "_patched", False):
        return

    from databricks.sdk.errors import TooManyRequests
    from databricks.sdk.errors.platform import RequestLimitExceeded
    from databricks.sdk.service.serving import ChatMessage, ChatMessageRole

    from app.api.agent import _workspace  # same browser sign-in as the agent

    def _embed_batch(batch):
        for attempt in range(6):  # about 1.5 minutes at most
            try:
                r = _workspace().serving_endpoints.query(name=cb.EMBED_ENDPOINT, input=batch)
                return [d.embedding for d in r.data]
            except (RequestLimitExceeded, TooManyRequests):
                wait = 5 * (attempt + 1)
                log.warning("Embeddings rate limit hit - waiting %ss (try %s of 6)", wait, attempt + 1)
                time.sleep(wait)
        raise RuntimeError("Embeddings model is still rate-limited. Wait a few minutes and try again.")

    def embed(texts, batch=4):
        cache = _load_cache()
        key = lambda t: hashlib.sha1(t.encode("utf-8")).hexdigest()  # noqa: E731
        missing = [t for t in dict.fromkeys(texts) if key(t) not in cache]
        for i in range(0, len(missing), batch):
            part = missing[i:i + batch]
            for t, v in zip(part, _embed_batch(part)):
                cache[key(t)] = v
            _save_cache(cache)  # save after every batch, so progress is never lost
            if i + batch < len(missing):
                time.sleep(1.5)  # stay under the Free Edition limit
        return [cache[key(t)] for t in texts]

    def chat(messages, max_tokens=1500):
        r = _workspace().serving_endpoints.query(
            name=cb.CHAT_ENDPOINT,
            messages=[ChatMessage(role=ChatMessageRole(m["role"]), content=m["content"]) for m in messages],
            max_tokens=max_tokens,
            temperature=0.0,
        )
        content = r.choices[0].message.content
        if isinstance(content, list):  # reasoning models: [thinking part, text part]
            content = "".join(p.get("text", "") for p in content
                              if isinstance(p, dict) and p.get("type") == "text")
        return content or ""

    cb.embed = embed
    cb.chat = chat
    cb._patched = True


def return_policy(question: str) -> dict:
    """Answer a returns / refunds / delivery / warranty question with Person 4's RAG chatbot."""
    try:
        result = _chatbot()(question)
    except Exception:
        log.exception("FAQ chatbot failed")  # the real error goes to app.log
        return {"answer": FAQ_DOWN, "sources": []}
    # Only pass on the answer and its sources. The raw passages ("retrieved") are
    # long, and the agent's LLM doesn't need them.
    return {"answer": result.get("answer", ""), "sources": result.get("sources", [])}


def customer_profile(customer_id: str) -> dict:
    """Profile card for the Assistant page: order summary + segment, for ONE customer only."""
    summary = my_orders(customer_id)
    seg = run_query(
        f"""SELECT segment_name FROM {GOLD}.customer_segments
            WHERE customer_unique_id = :cid
            LIMIT 1""",
        {"cid": customer_id},
    )
    profile = summary[0] if summary else {"customer_unique_id": customer_id}
    profile["segment"] = seg[0]["segment_name"] if seg else None
    return profile


def demo_customers(n: int = 5) -> list[str]:
    """A few real customer IDs for the demo 'log in as' list."""
    rows = run_query(
        f"""SELECT customer_unique_id FROM {GOLD}.customer_analytics
            ORDER BY num_orders DESC, total_spend DESC
            LIMIT {min(int(n), 20)}"""
    )
    return [r["customer_unique_id"] for r in rows]


def analytics_summary() -> dict:
    """Headline numbers for the Analytics page."""
    totals = run_query(
        f"""SELECT SUM(revenue) AS revenue, SUM(orders) AS orders, SUM(items) AS items
            FROM {GOLD}.sales_summary"""
    )[0]
    by_month = run_query(
        f"""SELECT month, SUM(revenue) AS revenue
            FROM {GOLD}.sales_summary
            GROUP BY month ORDER BY month"""
    )
    top_categories = run_query(
        f"""SELECT category, SUM(revenue) AS revenue
            FROM {GOLD}.sales_summary
            GROUP BY category ORDER BY revenue DESC
            LIMIT 10"""
    )
    return {"totals": totals, "by_month": by_month, "top_categories": top_categories}
