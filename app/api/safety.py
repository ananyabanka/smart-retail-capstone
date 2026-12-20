"""safety.py - simple input checks."""

import re


def valid_customer_id(cid: str) -> bool:
    """Olist customer_unique_id = 32 characters, 0-9 and a-f."""
    return bool(re.fullmatch(r"[0-9a-fA-F]{32}", cid or ""))
