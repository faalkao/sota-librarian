"""Facet coverage scoring."""

from __future__ import annotations

from sota_librarian.relevance.title_abstract import normalise_text


def facet_coverage_score(text: str, facets: list[str]) -> float:
    haystack = normalise_text(text)
    if not haystack or not facets:
        return 0.0
    hits = 0
    for facet in facets:
        words = [w for w in facet.lower().replace("/", " ").split() if len(w) > 2]
        if any(w in haystack for w in words):
            hits += 1
    return min(1.0, hits / max(1, min(len(facets), 12)))
