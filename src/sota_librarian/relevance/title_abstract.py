"""Title/abstract lexical scoring utilities."""

from __future__ import annotations

import re


def normalise_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").lower()).strip()


def term_coverage(text: str | None, terms: list[str]) -> float:
    haystack = normalise_text(text)
    if not haystack or not terms:
        return 0.0
    hits = sum(1 for term in terms if term.lower() in haystack)
    return min(1.0, hits / max(1, min(len(terms), 6)))


def weighted_title_abstract(title: str | None, abstract: str | None, terms: list[str]) -> float:
    return min(1.0, 0.6 * term_coverage(title, terms) + 0.4 * term_coverage(abstract, terms))
