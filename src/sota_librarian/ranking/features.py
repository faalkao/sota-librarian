"""Shared Stage 2 candidate/canonical data structures and feature helpers."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any


def normalise_whitespace(value: str | None) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())


def normalise_title(value: str | None) -> str:
    text = normalise_whitespace(value).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return normalise_whitespace(text)


def normalise_doi(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip().lower()
    text = re.sub(r"^https?://(dx\.)?doi\.org/", "", text)
    text = re.sub(r"^doi:\s*", "", text)
    text = text.strip().strip(".")
    return text or None


def normalise_identifier(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    return text or None


def normalise_arxiv_id(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip()
    text = re.sub(r"^arxiv:", "", text, flags=re.I)
    text = re.sub(r"^https?://arxiv\.org/(abs|pdf)/", "", text, flags=re.I)
    text = text.replace(".pdf", "")
    return text or None


def parse_int(value: Any) -> int | None:
    if value in (None, "", "None"):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def parse_bool(value: Any) -> bool | None:
    if value in (None, "", "None"):
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    return None


def split_authors(value: str | None) -> list[str]:
    if not value:
        return []
    return [a.strip() for a in re.split(r";|\|", value) if a.strip()]


def first_author_key(authors: list[str]) -> str:
    if not authors:
        return ""
    first = authors[0].lower()
    parts = re.findall(r"[a-z]+", first)
    return parts[-1] if parts else first


def author_overlap(a: list[str], b: list[str]) -> float:
    if not a or not b:
        return 0.0
    sa = {first_author_key([x]) for x in a if x}
    sb = {first_author_key([x]) for x in b if x}
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def text_contains_any(text: str, terms: list[str]) -> bool:
    text_l = text.lower()
    return any(term.lower() in text_l for term in terms)


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def years_since(year: int | None) -> int | None:
    if not year:
        return None
    return max(0, datetime.now(UTC).year - year)


def recency_score(year: int | None) -> float:
    age = years_since(year)
    if age is None:
        return 0.35
    if age <= 1:
        return 1.0
    if age <= 3:
        return 0.85
    if age <= 5:
        return 0.70
    if age <= 10:
        return 0.45
    return 0.25


def citation_score(citations: int | None) -> float:
    if citations is None:
        return 0.25
    return clamp01(math.log1p(max(0, citations)) / math.log1p(2000))


def title_similarity(a: str | None, b: str | None) -> float:
    na = normalise_title(a)
    nb = normalise_title(b)
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


@dataclass(slots=True)
class CandidatePaper:
    row_id: int
    title: str
    source: str
    abstract: str | None = None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    publication_date: str | None = None
    venue: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    semantic_scholar_id: str | None = None
    openalex_id: str | None = None
    crossref_id: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    landing_url: str | None = None
    pdf_url: str | None = None
    citation_count: int | None = None
    reference_count: int | None = None
    is_open_access: bool | None = None
    oa_status: str | None = None
    best_oa_pdf_url: str | None = None
    license: str | None = None
    raw_result_id: str | None = None

    @property
    def normalized_title(self) -> str:
        return normalise_title(self.title)

    @property
    def text_for_rules(self) -> str:
        return " ".join(filter(None, [self.title, self.abstract, self.venue]))

    @classmethod
    def from_csv_row(cls, row_id: int, row: dict[str, str]) -> "CandidatePaper":
        return cls(
            row_id=row_id,
            title=normalise_whitespace(row.get("title")) or "Untitled paper",
            source=normalise_whitespace(row.get("source")) or "unknown",
            abstract=normalise_whitespace(row.get("abstract")) or None,
            authors=split_authors(row.get("authors")),
            year=parse_int(row.get("year")),
            publication_date=normalise_whitespace(row.get("publication_date")) or None,
            venue=normalise_whitespace(row.get("venue")) or None,
            doi=normalise_doi(row.get("doi")),
            arxiv_id=normalise_arxiv_id(row.get("arxiv_id")),
            semantic_scholar_id=normalise_identifier(row.get("semantic_scholar_id")),
            openalex_id=normalise_identifier(row.get("openalex_id")),
            crossref_id=normalise_identifier(row.get("crossref_id")),
            pmid=normalise_identifier(row.get("pmid")),
            pmcid=normalise_identifier(row.get("pmcid")),
            landing_url=normalise_whitespace(row.get("landing_url")) or None,
            pdf_url=normalise_whitespace(row.get("pdf_url")) or None,
            citation_count=parse_int(row.get("citation_count")),
            reference_count=parse_int(row.get("reference_count")),
            is_open_access=parse_bool(row.get("is_open_access")),
            oa_status=normalise_whitespace(row.get("oa_status")) or None,
            best_oa_pdf_url=normalise_whitespace(row.get("best_oa_pdf_url")) or None,
            license=normalise_whitespace(row.get("license")) or None,
            raw_result_id=normalise_identifier(row.get("raw_result_id")),
        )


@dataclass(slots=True)
class CanonicalCluster:
    paper_id: str
    candidates: list[CandidatePaper]
    merge_reasons: list[str]

    @property
    def best(self) -> CandidatePaper:
        # Prefer rich metadata, DOI-bearing records, and abstracts.
        return sorted(
            self.candidates,
            key=lambda c: (
                bool(c.doi),
                len(c.abstract or ""),
                len(c.authors),
                c.citation_count or 0,
                bool(c.pdf_url or c.best_oa_pdf_url),
            ),
            reverse=True,
        )[0]

    @property
    def identifiers(self) -> dict[str, str]:
        ids = {}
        for c in self.candidates:
            for key in [
                "doi",
                "arxiv_id",
                "semantic_scholar_id",
                "openalex_id",
                "crossref_id",
                "pmid",
                "pmcid",
            ]:
                value = getattr(c, key)
                if value and key not in ids:
                    ids[key] = value
        return ids

    @property
    def sources(self) -> list[str]:
        return sorted({c.source for c in self.candidates if c.source})

    @property
    def max_citation_count(self) -> int | None:
        values = [c.citation_count for c in self.candidates if c.citation_count is not None]
        return max(values) if values else None

    @property
    def is_open_access(self) -> bool | None:
        vals = [c.is_open_access for c in self.candidates if c.is_open_access is not None]
        return any(vals) if vals else None

    @property
    def best_pdf_url(self) -> str | None:
        for c in self.candidates:
            if c.best_oa_pdf_url:
                return c.best_oa_pdf_url
        for c in self.candidates:
            if c.pdf_url:
                return c.pdf_url
        return None
