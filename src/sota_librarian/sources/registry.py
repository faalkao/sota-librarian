"""Source adapter registry."""

from __future__ import annotations

from collections.abc import Iterable

from sota_librarian.config import Settings
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.arxiv import ArxivAdapter
from sota_librarian.sources.crossref import CrossrefAdapter
from sota_librarian.sources.openalex import OpenAlexAdapter
from sota_librarian.sources.semantic_scholar import SemanticScholarAdapter
from sota_librarian.sources.unpaywall import UnpaywallAdapter
from sota_librarian.sources.base import SourceAdapter

# Stage 8 adapters/placeholders
from sota_librarian.sources.pubmed import PubMedAdapter
from sota_librarian.sources.europe_pmc import EuropePMCAdapter
from sota_librarian.sources.datacite import DataCiteAdapter
from sota_librarian.sources.core import CoreAdapter
from sota_librarian.sources.agris import AGRISAdapter
from sota_librarian.sources.cgiar_irri_manual import CGIARIRRIManualAdapter
from sota_librarian.sources.google_scholar_manual import GoogleScholarManualAdapter
from sota_librarian.sources.scopus import ScopusAdapter
from sota_librarian.sources.web_of_science import WebOfScienceAdapter
from sota_librarian.sources.cab_abstracts import CABAbstractsAdapter
from sota_librarian.sources.github import GitHubAdapter
from sota_librarian.sources.huggingface import HuggingFaceAdapter
from sota_librarian.sources.papers_with_code import PapersWithCodeAdapter


SUPPORTED_SOURCES = {
    "arxiv",
    "openalex",
    "semantic_scholar",
    "crossref",
    "unpaywall",
    "pubmed",
    "europe_pmc",
    "datacite",
    "core",
    "agris",
    "cgiar_irri_manual",
    "manual_curated",
    "google_scholar_manual",
    "scopus",
    "web_of_science",
    "cab_abstracts",
    "github",
    "huggingface",
    "papers_with_code",
}


def create_adapter(source: str, http: ScholarlyHTTPClient, settings: Settings) -> SourceAdapter:
    if source == "arxiv":
        return ArxivAdapter(http)
    if source == "openalex":
        return OpenAlexAdapter(http, settings)
    if source == "semantic_scholar":
        return SemanticScholarAdapter(http, settings)
    if source == "crossref":
        return CrossrefAdapter(http, settings)
    if source == "unpaywall":
        return UnpaywallAdapter(http, settings)
    if source == "pubmed":
        return PubMedAdapter(http, settings)
    if source == "europe_pmc":
        return EuropePMCAdapter(http, settings)
    if source == "datacite":
        return DataCiteAdapter(http, settings)
    if source == "core":
        return CoreAdapter(http, settings)
    if source == "agris":
        return AGRISAdapter(http, settings)
    if source in {"cgiar_irri_manual", "manual_curated"}:
        return CGIARIRRIManualAdapter(http, settings)
    if source == "google_scholar_manual":
        return GoogleScholarManualAdapter(http, settings)
    if source == "scopus":
        return ScopusAdapter(http, settings)
    if source == "web_of_science":
        return WebOfScienceAdapter(http, settings)
    if source == "cab_abstracts":
        return CABAbstractsAdapter(http, settings)
    if source == "github":
        return GitHubAdapter(http, settings)
    if source == "huggingface":
        return HuggingFaceAdapter(http, settings)
    if source == "papers_with_code":
        return PapersWithCodeAdapter(http, settings)
    raise ValueError(f"Unsupported source: {source}")


def validate_sources(sources: Iterable[str]) -> list[str]:
    normalised = [s.strip() for s in sources if s.strip()]
    unknown = sorted(set(normalised) - SUPPORTED_SOURCES)
    if unknown:
        raise ValueError(f"Unsupported source(s): {', '.join(unknown)}")
    return normalised
