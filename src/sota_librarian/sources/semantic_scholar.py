"""Semantic Scholar source adapter."""

from __future__ import annotations

from sota_librarian.config import Settings
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery


class SemanticScholarAdapter(SourceAdapter):
    name = "semantic_scholar"
    supports_topic_search = True

    def __init__(self, http: ScholarlyHTTPClient, settings: Settings) -> None:
        self.http = http
        self.settings = settings

    def build_queries(self, topic: str, max_results: int) -> list[SourceQuery]:
        return [SourceQuery(source=self.name, query_text=topic, max_results=max_results)]

    def search(self, query: SourceQuery) -> list[RawSourceRecord]:
        headers = {}
        if self.settings.env.semantic_scholar_api_key:
            headers["x-api-key"] = self.settings.env.semantic_scholar_api_key
        fields = ",".join(
            [
                "paperId",
                "externalIds",
                "url",
                "title",
                "abstract",
                "venue",
                "year",
                "publicationDate",
                "citationCount",
                "referenceCount",
                "isOpenAccess",
                "openAccessPdf",
                "authors",
            ]
        )
        result = self.http.get(
            self.name,
            "https://api.semanticscholar.org/graph/v1/paper/search",
            params={"query": query.query_text, "limit": min(query.max_results, 100), "fields": fields},
            headers=headers,
        )
        data = result.json()
        return [
            RawSourceRecord(
                source=self.name,
                source_record_id=item.get("paperId"),
                raw=item,
                retrieved_url=result.url,
            )
            for item in data.get("data", [])
        ]

    def normalise(self, record: RawSourceRecord) -> NormalisedCandidate:
        raw = record.raw
        external = raw.get("externalIds") or {}
        oa_pdf = raw.get("openAccessPdf") or {}
        return NormalisedCandidate(
            title=raw.get("title") or "Untitled Semantic Scholar record",
            source=self.name,
            abstract=raw.get("abstract"),
            authors=[a.get("name") for a in raw.get("authors", []) if a.get("name")],
            year=raw.get("year"),
            publication_date=raw.get("publicationDate"),
            venue=raw.get("venue"),
            doi=_normalise_doi(external.get("DOI")),
            arxiv_id=external.get("ArXiv"),
            pmid=external.get("PubMed"),
            pmcid=external.get("PubMedCentral"),
            semantic_scholar_id=raw.get("paperId"),
            landing_url=raw.get("url"),
            pdf_url=oa_pdf.get("url"),
            citation_count=raw.get("citationCount"),
            reference_count=raw.get("referenceCount"),
            is_open_access=raw.get("isOpenAccess"),
            best_oa_pdf_url=oa_pdf.get("url"),
        )


def _normalise_doi(value: str | None) -> str | None:
    if not value:
        return None
    return value.lower().replace("https://doi.org/", "").replace("doi:", "").strip()
