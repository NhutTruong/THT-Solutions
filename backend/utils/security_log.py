"""Helpers to avoid leaking secrets (cookies, tokens) into logs."""


def mask_secret(value: str | None, *, head: int = 4, tail: int = 2) -> str:
    """Return a non-reversible preview for debugging only."""
    s = (value or "").strip()
    if not s:
        return ""
    if len(s) <= head + tail + 2:
        return "***"
    return f"{s[:head]}…{s[-tail:]} (len={len(s)})"


def mask_cookie_header(cookie: str | None) -> str:
    return mask_secret(cookie, head=4, tail=2)
