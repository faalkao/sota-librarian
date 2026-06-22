"""DataCite adapter for datasets and research outputs."""

from __future__ import annotations

from typing import Any

from sota_librarian.config import Settings
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery


class DataCiteAdapter(SourceAdapter):
    name = "datacite"
    supports_topic_search = True
    supports_doi_lookup = False

    def __init__(self, http: ScholarlyHTTPClient | None = None, settings: Settings | None = None) -> None:
        self.http = http
        self.settings = settings

    def build_queries(self, topic: str, max_results: int) -> list[SourceQuery]:
        return [SourceQuery(source=self.name, query_text=topic, max_results=max_results, query_type="topic_search", facet="stage8")]

    def search(self, query: SourceQuery) -> list[RawSourceRecord]:
        
        if not self.http:
            return []
        result = self.http.get(self.name, "https://api.datacite.org/dois", params={"query": query.query_text, "page[size]": min(query.max_results, 100)})
        records = result.json().get("data", [])
        out = []
        for r in records:
            a = r.get("attributes", {})
            titles = a.get("titles") or []
            out.append(RawSourceRecord(source=self.name, source_record_id=r.get("id"), raw={"title": titles[0].get("title") if titles else r.get("id"), "abstract": (a.get("descriptions") or [{}])[0].get("description"), "year": int(a.get("publicationYear")) if a.get("publicationYear") else None, "doi": a.get("doi"), "url": a.get("url"), "venue": "DataCite"}, retrieved_url=result.url))
        return out
        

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
