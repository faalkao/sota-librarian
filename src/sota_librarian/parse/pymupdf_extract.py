"""PyMuPDF based text and metadata extraction for Stage 4."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

_DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)


@dataclass(slots=True)
class ExtractedPage:
    page_number: int
    text: str


@dataclass(slots=True)
class ExtractedPDF:
    path: Path
    title: str | None
    author: str | None
    doi: str | None
    page_count: int
    pages: list[ExtractedPage]

    @property
    def full_text(self) -> str:
        return "\n\n".join(page.text for page in self.pages if page.text)


def extract_pdf(path: Path, max_pages_for_doi: int = 5) -> ExtractedPDF:
    """Extract metadata and page text from a PDF using PyMuPDF."""

    with fitz.open(path) as doc:
        metadata = doc.metadata or {}
        pages: list[ExtractedPage] = []
        doi: str | None = None
        for idx, page in enumerate(doc):
            text = page.get_text("text") or ""
            pages.append(ExtractedPage(page_number=idx + 1, text=text))
            if doi is None and idx < max_pages_for_doi:
                doi = find_doi(text)
        title = _clean_meta(metadata.get("title"))
        author = _clean_meta(metadata.get("author"))
        if not title:
            title = infer_title_from_first_page(pages[0].text if pages else "")
        return ExtractedPDF(path=path, title=title, author=author, doi=doi, page_count=doc.page_count, pages=pages)


def find_doi(text: str | None) -> str | None:
    if not text:
        return None
    match = _DOI_RE.search(text)
    if not match:
        return None
    return match.group(0).rstrip(".,;)").lower()


def infer_title_from_first_page(text: str) -> str | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    candidates = []
    for line in lines[:20]:
        if 8 <= len(line) <= 180 and not line.lower().startswith(("abstract", "keywords", "doi")):
            candidates.append(line)
    return candidates[0] if candidates else None


def _clean_meta(value: str | None) -> str | None:
    if not value:
        return None
    value = " ".join(str(value).split())
    return value or None
