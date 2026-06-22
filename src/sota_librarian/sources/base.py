"""Source-adapter contracts for Stage 1 scholarly discovery.

Stage 1 adapters perform metadata discovery only. They do not download PDFs.
PDF acquisition starts in Stage 3 and will use the same candidate identifiers and
open-access hints produced here.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceQuery:
    source: str
    query_text: str
    max_results: int = 100
    query_type: str = "topic_search"
    facet: str | None = None
    filters: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RawSourceRecord:
    source: str
    raw: dict[str, Any]
    source_record_id: str | None = None
    retrieved_url: str | None = None


@dataclass(frozen=True)
class NormalisedCandidate:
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


class SourceAdapter(ABC):
    """Base class for source adapters.

    Adapters return raw records first. Raw records are stored exactly in SQLite
    and JSON files before normalisation, preserving auditability.
    """

    name: str
    supports_topic_search: bool = True
    supports_doi_lookup: bool = False

    @abstractmethod
    def build_queries(self, topic: str, max_results: int) -> list[SourceQuery]:
        """Build source-specific queries from a free-text topic."""

    @abstractmethod
    def search(self, query: SourceQuery) -> list[RawSourceRecord]:
        """Run a source query and return raw records."""

    @abstractmethod
    def normalise(self, record: RawSourceRecord) -> NormalisedCandidate:
        """Map a raw source record to the common candidate schema."""

    def lookup_doi(self, doi: str) -> RawSourceRecord | None:
        """Optional DOI lookup/enrichment hook used by Unpaywall in Stage 1."""
        raise NotImplementedError(f"{self.name} does not support DOI lookup")
