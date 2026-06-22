"""Deterministic domain checks for low-emission rice relevance."""

from __future__ import annotations

from sota_librarian.relevance.low_emission_rice_profile import (
    GEOGRAPHY_TERMS,
    LOW_EMISSION_TERMS,
    MRV_TERMS,
    NEGATIVE_TERMS,
    RICE_TERMS,
    SCALING_TERMS,
)
from sota_librarian.relevance.title_abstract import term_coverage


def rice_domain_score(title: str | None, abstract: str | None) -> float:
    return max(term_coverage(title, RICE_TERMS), term_coverage(abstract, RICE_TERMS))


def low_emission_score(title: str | None, abstract: str | None) -> float:
    return max(term_coverage(title, LOW_EMISSION_TERMS), term_coverage(abstract, LOW_EMISSION_TERMS))


def mrv_score(title: str | None, abstract: str | None) -> float:
    return max(term_coverage(title, MRV_TERMS), term_coverage(abstract, MRV_TERMS))


def scaling_score(title: str | None, abstract: str | None) -> float:
    return max(term_coverage(title, SCALING_TERMS), term_coverage(abstract, SCALING_TERMS))


def geography_score(title: str | None, abstract: str | None) -> float:
    return max(term_coverage(title, GEOGRAPHY_TERMS), term_coverage(abstract, GEOGRAPHY_TERMS))


def negative_penalty(title: str | None, abstract: str | None) -> float:
    return max(term_coverage(title, NEGATIVE_TERMS), term_coverage(abstract, NEGATIVE_TERMS))
