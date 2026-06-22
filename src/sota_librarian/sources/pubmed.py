"""PubMed / NCBI adapter for metadata discovery."""

from __future__ import annotations

from typing import Any

from sota_librarian.config import Settings
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery


class PubMedAdapter(SourceAdapter):
    name = "pubmed"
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
        params = {"db": "pubmed", "term": query.query_text, "retmode": "json", "retmax": min(query.max_results, 100)}
        if self.settings and self.settings.env.ncbi_api_key:
            params["api_key"] = self.settings.env.ncbi_api_key
        result = self.http.get(self.name, "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi", params=params)
        ids = (result.json().get("esearchresult") or {}).get("idlist", [])
        # Stage 8 keeps this lightweight: detailed efetch enrichment is deferred.
        return [RawSourceRecord(source=self.name, source_record_id=pmid, raw={"title": f"PubMed record {pmid}", "pmid": pmid, "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"}, retrieved_url=result.url) for pmid in ids]
        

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
