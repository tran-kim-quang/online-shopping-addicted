"""Query term extraction and OR/phrase tsquery builder for full-text search."""

from __future__ import annotations

import re
import unicodedata

_MAX_QUERY_TERMS = 12
_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

# Matched on accented lowercase tokens before unaccenting (e.g. "trong" is a stopword,
# whereas "trọng" in "trọng lượng" is preserved).
STOPWORDS_VI: frozenset[str] = frozenset(
    {
        "của",
        "này",
        "kia",
        "đó",
        "đấy",
        "là",
        "có",
        "không",
        "ko",
        "và",
        "hay",
        "hoặc",
        "với",
        "cho",
        "thì",
        "mà",
        "được",
        "bị",
        "những",
        "các",
        "một",
        "cái",
        "chiếc",
        "con",
        "sản",
        "phẩm",
        "bao",
        "nhiêu",
        "gì",
        "nào",
        "sao",
        "thế",
        "như",
        "ạ",
        "ơi",
        "vậy",
        "nhé",
        "shop",
        "mình",
        "tôi",
        "bạn",
        "em",
        "anh",
        "chị",
        "hỏi",
        "biết",
        "về",
        "ở",
        "trong",
        "lắm",
        "rất",
        "nhỉ",
        "hả",
        "đâu",
        "khi",
        "nếu",
        "thể",
    }
)

STOPWORDS_EN: frozenset[str] = frozenset(
    {
        "the",
        "a",
        "an",
        "of",
        "is",
        "are",
        "what",
        "how",
        "much",
        "many",
        "this",
        "that",
        "it",
        "does",
        "do",
        "for",
        "to",
        "in",
        "on",
        "and",
        "or",
        "product",
        "please",
        "tell",
        "me",
        "about",
    }
)

_ALL_STOPWORDS: frozenset[str] = STOPWORDS_VI | STOPWORDS_EN


def extract_terms(query: str) -> list[str]:
    """Extract up to 12 deduplicated content tokens from ``query`` (preserving order)."""
    if not query:
        return []
    seen: set[str] = set()
    terms: list[str] = []
    # NFC first: decomposed Vietnamese marks are not ``\w`` and would split syllables.
    for raw in _TOKEN_RE.findall(unicodedata.normalize("NFC", query).lower()):
        if raw in _ALL_STOPWORDS:
            continue
        if len(raw) == 1 and not raw.isdigit():
            continue
        if raw in seen:
            continue
        seen.add(raw)
        terms.append(raw)
        if len(terms) >= _MAX_QUERY_TERMS:
            break
    return terms


def build_or_tsquery_text(terms: list[str]) -> str | None:
    """Build a ``to_tsquery`` expression with adjacent 2-word phrases OR'd with single tokens."""
    if not terms:
        return None
    phrases = [f"({terms[idx]} <-> {terms[idx + 1]})" for idx in range(len(terms) - 1)]
    return " | ".join([*phrases, *terms])
