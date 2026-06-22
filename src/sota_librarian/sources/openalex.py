"""OpenAlex source adapter."""

from __future__ import annotations

from typing import Any

from sota_librarian.config import Settings
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery


class OpenAlexAdapter(SourceAdapter):
    name = "openalex"
    supports_topic_search = True

    def __init__(self, http: ScholarlyHTTPClient, settings: Settings) -> None:
        self.http = http
        self.settings = settings

    def build_queries(self, topic: str, max_results: int) -> list[SourceQuery]:
        return [SourceQuery(source=self.name, query_text=topic, max_results=max_results)]

    def search(self, query: SourceQuery) -> list[RawSourceRecord]:
        params: dict[str, Any] = {
            "search": query.query_text,
            "per-page": min(query.max_results, 200),
            "sort": "relevance_score:desc",
        }
        if self.settings.env.openalex_api_key:
            params["api_key"] = self.settings.env.openalex_api_key
        result = self.http.get(self.name, "https://api.openalex.org/works", params=params)
        data = result.json()
        return [
            RawSourceRecord(
                source=self.name,
                source_record_id=item.get("id"),
                raw=item,
                retrieved_url=result.url,
            )
            for item in data.get("results", [])
        ]

    def normalise(self, record: RawSourceRecord) -> NormalisedCandidate:
        raw = record.raw
        doi = raw.get("doi")
        doi = doi.replace("https://doi.org/", "").lower() if doi else None
        authors = []
        for authorship in raw.get("authorships", []) or []:
            author = authorship.get("author") or {}
            if author.get("display_name"):
                authors.append(author["display_name"])
        primary_location = raw.get("primary_location") or {}
        source = primary_location.get("source") or {}
        oa = raw.get("open_access") or {}
        best_oa = raw.get("best_oa_location") or {}
        return NormalisedCandidate(
            title=raw.get("display_name") or raw.get("title") or "Untitled OpenAlex record",
            source=self.name,
            abstract=_reconstruct_abstract(raw.get("abstract_inverted_index")),
            authors=authors,
            year=raw.get("publication_year"),
            publication_date=raw.get("publication_date"),
            venue=source.get("display_name"),
            doi=doi,
            openalex_id=raw.get("id"),
            landing_url=raw.get("id") or raw.get("landing_page_url"),
            pdf_url=best_oa.get("pdf_url") or primary_location.get("pdf_url"),
            citation_count=raw.get("cited_by_count"),
            is_open_access=oa.get("is_oa"),
            oa_status=oa.get("oa_status"),
            best_oa_pdf_url=best_oa.get("pdf_url"),
            license=best_oa.get("license"),
        )


def _reconstruct_abstract(index: dict[str, list[int]] | None) -> str | None:
    if not index:
        return None
    positions: list[tuple[int, str]] = []
    for word, locs in index.items():
        for loc in locs:
            positions.append((loc, word))
    return " ".join(word for _, word in sorted(positions)) if positions else None
