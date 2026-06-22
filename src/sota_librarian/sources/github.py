"""GitHub enrichment adapter for code/tool signals."""

from __future__ import annotations

from typing import Any

from sota_librarian.config import Settings
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery


class GitHubAdapter(SourceAdapter):
    name = "github"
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
        headers = {}
        token = getattr(self.settings.env, "github_token", None) if self.settings else None
        if token:
            headers["Authorization"] = f"Bearer {token}"
        result = self.http.get(self.name, "https://api.github.com/search/repositories", params={"q": query.query_text, "per_page": min(query.max_results, 30)}, headers=headers or None)
        records = result.json().get("items", [])
        return [RawSourceRecord(source=self.name, source_record_id=str(r.get("id")), raw={"title": r.get("full_name"), "abstract": r.get("description"), "venue": "GitHub", "url": r.get("html_url"), "citation_count": r.get("stargazers_count")}, retrieved_url=result.url) for r in records]
        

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
