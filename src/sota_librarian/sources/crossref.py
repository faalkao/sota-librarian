"""Crossref source adapter for DOI and publisher metadata discovery."""

from __future__ import annotations

from typing import Any

from sota_librarian.config import Settings
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery


class CrossrefAdapter(SourceAdapter):
    name = "crossref"
    supports_topic_search = True

    def __init__(self, http: ScholarlyHTTPClient, settings: Settings) -> None:
        self.http = http
        self.settings = settings

    def build_queries(self, topic: str, max_results: int) -> list[SourceQuery]:
        return [SourceQuery(source=self.name, query_text=topic, max_results=max_results)]

    def search(self, query: SourceQuery) -> list[RawSourceRecord]:
        params: dict[str, Any] = {
            "query.bibliographic": query.query_text,
            "rows": min(query.max_results, 100),
            "sort": "relevance",
            "order": "desc",
        }
        mailto = self.settings.env.crossref_mailto or self.settings.env.contact_email
        if mailto:
            params["mailto"] = mailto
        result = self.http.get(self.name, "https://api.crossref.org/works", params=params)
        data = result.json()
        items = data.get("message", {}).get("items", [])
        return [
            RawSourceRecord(
                source=self.name,
                source_record_id=item.get("DOI"),
                raw=item,
                retrieved_url=result.url,
            )
            for item in items
        ]

    def normalise(self, record: RawSourceRecord) -> NormalisedCandidate:
        raw = record.raw
        title = _first(raw.get("title")) or "Untitled Crossref record"
        container = _first(raw.get("container-title"))
        date_parts = (raw.get("published-print") or raw.get("published-online") or raw.get("created") or {}).get("date-parts") or []
        year = date_parts[0][0] if date_parts and date_parts[0] else None
        authors = []
        for author in raw.get("author", []) or []:
            name = " ".join(part for part in [author.get("given"), author.get("family")] if part)
            if name:
                authors.append(name)
        licenses = raw.get("license") or []
        license_url = licenses[0].get("URL") if licenses else None
        return NormalisedCandidate(
            title=title,
            source=self.name,
            abstract=raw.get("abstract"),
            authors=authors,
            year=year,
            publication_date=_date_from_parts(date_parts),
            venue=container,
            doi=_normalise_doi(raw.get("DOI")),
            crossref_id=raw.get("DOI"),
            landing_url=raw.get("URL"),
            reference_count=raw.get("reference-count"),
            is_open_access=bool(license_url) if license_url else None,
            license=license_url,
        )


def _first(value: list[str] | None) -> str | None:
    return value[0] if value else None


def _normalise_doi(value: str | None) -> str | None:
    if not value:
        return None
    return value.lower().replace("https://doi.org/", "").replace("doi:", "").strip()


def _date_from_parts(parts: list[list[int]]) -> str | None:
    if not parts or not parts[0]:
        return None
    vals = parts[0]
    if len(vals) >= 3:
        return f"{vals[0]:04d}-{vals[1]:02d}-{vals[2]:02d}"
    if len(vals) == 2:
        return f"{vals[0]:04d}-{vals[1]:02d}"
    return f"{vals[0]:04d}"
