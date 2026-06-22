"""arXiv source adapter.

Uses the public arXiv Atom API for metadata and preprint PDF links. This Stage 1
adapter stores metadata only; Stage 3 will decide whether to acquire PDFs.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"


class ArxivAdapter(SourceAdapter):
    name = "arxiv"
    supports_topic_search = True

    def __init__(self, http: ScholarlyHTTPClient) -> None:
        self.http = http

    def build_queries(self, topic: str, max_results: int) -> list[SourceQuery]:
        return [
            SourceQuery(
                source=self.name,
                query_text=topic,
                max_results=max_results,
                query_type="topic_search",
            )
        ]

    def search(self, query: SourceQuery) -> list[RawSourceRecord]:
        result = self.http.get(
            self.name,
            "https://export.arxiv.org/api/query",
            params={
                "search_query": f"all:{query.query_text}",
                "start": 0,
                "max_results": query.max_results,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            },
        )
        root = ET.fromstring(result.text)
        records: list[RawSourceRecord] = []
        for entry in root.findall(f"{ATOM}entry"):
            raw = self._entry_to_dict(entry)
            records.append(
                RawSourceRecord(
                    source=self.name,
                    source_record_id=raw.get("arxiv_id"),
                    raw=raw,
                    retrieved_url=result.url,
                )
            )
        return records

    def normalise(self, record: RawSourceRecord) -> NormalisedCandidate:
        raw = record.raw
        year = _year_from_date(raw.get("published") or raw.get("updated"))
        return NormalisedCandidate(
            title=_clean_ws(raw.get("title") or "Untitled arXiv record"),
            source=self.name,
            abstract=_clean_ws(raw.get("summary")) if raw.get("summary") else None,
            authors=raw.get("authors", []),
            year=year,
            publication_date=raw.get("published"),
            venue="arXiv",
            doi=_normalise_doi(raw.get("doi")),
            arxiv_id=raw.get("arxiv_id"),
            landing_url=raw.get("id"),
            pdf_url=raw.get("pdf_url"),
            is_open_access=True,
            oa_status="preprint",
        )

    @staticmethod
    def _entry_to_dict(entry: ET.Element) -> dict[str, Any]:
        entry_id = _text(entry.find(f"{ATOM}id"))
        arxiv_id = entry_id.rsplit("/", 1)[-1] if entry_id else None
        arxiv_id = arxiv_id.replace("v1", "") if arxiv_id and re.search(r"v\d+$", arxiv_id) else arxiv_id
        pdf_url = None
        for link in entry.findall(f"{ATOM}link"):
            if link.attrib.get("title") == "pdf" or link.attrib.get("type") == "application/pdf":
                pdf_url = link.attrib.get("href")
        doi = _text(entry.find(f"{ARXIV}doi"))
        primary_category = entry.find(f"{ARXIV}primary_category")
        return {
            "id": entry_id,
            "arxiv_id": arxiv_id,
            "title": _text(entry.find(f"{ATOM}title")),
            "summary": _text(entry.find(f"{ATOM}summary")),
            "published": _text(entry.find(f"{ATOM}published")),
            "updated": _text(entry.find(f"{ATOM}updated")),
            "doi": doi,
            "primary_category": primary_category.attrib.get("term") if primary_category is not None else None,
            "categories": [cat.attrib.get("term") for cat in entry.findall(f"{ATOM}category")],
            "authors": [_text(a.find(f"{ATOM}name")) for a in entry.findall(f"{ATOM}author")],
            "pdf_url": pdf_url,
        }


def _text(node: ET.Element | None) -> str | None:
    return node.text.strip() if node is not None and node.text else None


def _clean_ws(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _normalise_doi(value: str | None) -> str | None:
    if not value:
        return None
    return value.lower().replace("https://doi.org/", "").replace("doi:", "").strip()


def _year_from_date(value: str | None) -> int | None:
    if not value or len(value) < 4:
        return None
    try:
        return int(value[:4])
    except ValueError:
        return None
