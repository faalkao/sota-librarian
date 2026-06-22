"""CORE open-access metadata/full-text discovery adapter."""

from __future__ import annotations

from typing import Any

from sota_librarian.config import Settings
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery


class CoreAdapter(SourceAdapter):
    name = "core"
    supports_topic_search = True
    supports_doi_lookup = False

    def __init__(self, http: ScholarlyHTTPClient | None = None, settings: Settings | None = None) -> None:
        self.http = http
        self.settings = settings

    def build_queries(self, topic: str, max_results: int) -> list[SourceQuery]:
        return [SourceQuery(source=self.name, query_text=topic, max_results=max_results, query_type="topic_search", facet="stage8")]

    def search(self, query: SourceQuery) -> list[RawSourceRecord]:
        
        if not self.http or not (self.settings and self.settings.env.core_api_key):
            return []
        result = self.http.get(self.name, "https://api.core.ac.uk/v3/search/works", params={"q": query.query_text, "limit": min(query.max_results, 100)}, headers={"Authorization": f"Bearer {self.settings.env.core_api_key}"})
        records = result.json().get("results", [])
        return [RawSourceRecord(source=self.name, source_record_id=str(r.get("id")), raw={"title": r.get("title"), "abstract": r.get("abstract"), "year": r.get("yearPublished"), "doi": r.get("doi"), "url": r.get("downloadUrl") or r.get("sourceFulltextUrls", [None])[0], "pdf_url": r.get("downloadUrl"), "venue": "CORE"}, retrieved_url=result.url) for r in records]
        

    def normalise(self, record: RawSourceRecord) -> NormalisedCandidate:
        raw = record.raw
        return NormalisedCandidate(
            title=raw.get("title") or raw.get("display_name") or raw.get("name") or "Untitled record",
            source=self.name,
            abstract=raw.get("abstract") or raw.get("summary") or raw.get("description"),
            authors=raw.get("authors", []) if isinstance(raw.get("authors", []), list) else [],
            year=raw.get("year"),
            venue=raw.get("venue") or raw.get("source") or raw.get("repository"),
            doi=(raw.get("doi") or "").replace("https://doi.org/", "").lower() or None,
            landing_url=raw.get("url") or raw.get("html_url"),
            pdf_url=raw.get("pdf_url"),
            citation_count=raw.get("citation_count"),
        )
