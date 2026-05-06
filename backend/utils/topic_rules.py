"""
Topic keyword rule matching (AND/OR/NOT).
- main_keyword: required (AND)
    - If it contains " OR ", match any token.
    - If it contains " AND ", require all tokens.
    - Otherwise, treat as simple phrase.
- related_keywords: optional OR list (any match if provided).
- exclude_keywords: NOT list (no keyword may match).
"""
from __future__ import annotations

from typing import Iterable, Tuple
from unidecode import unidecode


def _normalize(text: str) -> str:
    base = " ".join(text.lower().strip().split())
    return " ".join(unidecode(base).split())


def _split_logic(keyword: str) -> Tuple[str, list[str]]:
    raw = _normalize(keyword)
    if " or " in raw:
        return "or", [t.strip() for t in raw.split(" or ") if t.strip()]
    if " and " in raw:
        return "and", [t.strip() for t in raw.split(" and ") if t.strip()]
    return "phrase", [raw]


def _match_logic(text: str, keyword: str) -> bool:
    logic, tokens = _split_logic(keyword)
    if not tokens:
        return False
    if logic == "phrase":
        return tokens[0] in text
    if logic == "or":
        return any(t in text for t in tokens)
    # "and"
    return all(t in text for t in tokens)


def match_topic(
    text: str,
    main_keyword: str,
    related_keywords: Iterable[str] | None = None,
    exclude_keywords: Iterable[str] | None = None,
) -> Tuple[bool, list[str]]:
    """
    Returns (matched, matched_keywords).
    """
    clean = _normalize(text)
    matched: list[str] = []

    if not main_keyword or not _match_logic(clean, main_keyword):
        return False, matched
    matched.append(main_keyword)

    # Exclude keywords (NOT)
    if exclude_keywords:
        for kw in exclude_keywords:
            if kw and _match_logic(clean, kw):
                return False, matched

    # Related keywords (OR)
    if related_keywords:
        for kw in related_keywords:
            if kw and _match_logic(clean, kw):
                matched.append(kw)
                break
        else:
            # related_keywords provided but none matched
            return False, matched

    return True, matched
