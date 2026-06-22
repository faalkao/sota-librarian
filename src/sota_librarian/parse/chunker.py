"""Section-aware-ish chunking for Stage 4.

This is intentionally simple and deterministic. Later stages can replace the
section detection with GROBID/TEI while keeping the same ChunkRecord contract.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sota_librarian.parse.pymupdf_extract import ExtractedPDF

_SECTION_PATTERNS = [
    ("abstract", re.compile(r"^\s*abstract\b", re.IGNORECASE)),
    ("introduction", re.compile(r"^\s*(\d+\.?\s*)?introduction\b", re.IGNORECASE)),
    ("methods", re.compile(r"^\s*(\d+\.?\s*)?(methods?|methodology|materials and methods)\b", re.IGNORECASE)),
    ("results", re.compile(r"^\s*(\d+\.?\s*)?results\b", re.IGNORECASE)),
    ("discussion", re.compile(r"^\s*(\d+\.?\s*)?discussion\b", re.IGNORECASE)),
    ("conclusion", re.compile(r"^\s*(\d+\.?\s*)?(conclusion|conclusions)\b", re.IGNORECASE)),
    ("references", re.compile(r"^\s*(references|bibliography)\b", re.IGNORECASE)),
]


@dataclass(slots=True)
class ChunkRecord:
    section_type: str
    section_title: str | None
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    text: str
    token_count: int


def chunk_extracted_pdf(extracted: ExtractedPDF, chunk_tokens: int = 800, overlap_tokens: int = 100) -> list[ChunkRecord]:
    """Chunk extracted PDF text by pages and approximate section type."""

    chunks: list[ChunkRecord] = []
    global_char = 0
    for page in extracted.pages:
        text = _normalise_text(page.text)
        if not text:
            global_char += len(page.text or "")
            continue
        section_type, section_title = infer_section(text, page.page_number)
        page_chunks = _chunk_text(text, chunk_tokens=chunk_tokens, overlap_tokens=overlap_tokens)
        local_search_start = 0
        for chunk_text in page_chunks:
            local_start = text.find(chunk_text[:80], local_search_start)
            if local_start < 0:
                local_start = local_search_start
            local_end = min(len(text), local_start + len(chunk_text))
            local_search_start = max(local_end - 20, 0)
            chunks.append(
                ChunkRecord(
                    section_type=section_type,
                    section_title=section_title,
                    page_start=page.page_number,
                    page_end=page.page_number,
                    char_start=global_char + local_start,
                    char_end=global_char + local_end,
                    text=chunk_text,
                    token_count=len(chunk_text.split()),
                )
            )
        global_char += len(page.text or "") + 2
    return chunks


def infer_section(text: str, page_number: int) -> tuple[str, str | None]:
    first_lines = [line.strip() for line in text.splitlines()[:12] if line.strip()]
    joined = "\n".join(first_lines)
    for section_type, pattern in _SECTION_PATTERNS:
        for line in first_lines:
            if pattern.search(line):
                return section_type, line[:200]
    if page_number == 1 and "abstract" in joined.lower():
        return "abstract", "Abstract"
    return "body", None


def text_quality_score(full_text: str, page_count: int) -> float:
    if page_count <= 0:
        return 0.0
    chars = len(full_text or "")
    words = len((full_text or "").split())
    chars_per_page = chars / page_count
    word_ratio = min(words / max(chars / 6, 1), 1.0)
    section_signal = 1.0 if re.search(r"\b(abstract|introduction|methods|results|references)\b", full_text or "", re.I) else 0.0
    doi_signal = 1.0 if re.search(r"\b10\.\d{4,9}/", full_text or "", re.I) else 0.0
    char_score = min(chars_per_page / 1500, 1.0)
    return round(0.45 * char_score + 0.25 * word_ratio + 0.20 * section_signal + 0.10 * doi_signal, 4)


def _chunk_text(text: str, chunk_tokens: int, overlap_tokens: int) -> list[str]:
    words = text.split()
    if not words:
        return []
    if len(words) <= chunk_tokens:
        return [" ".join(words)]
    chunks = []
    step = max(chunk_tokens - overlap_tokens, 1)
    for start in range(0, len(words), step):
        window = words[start : start + chunk_tokens]
        if not window:
            break
        chunks.append(" ".join(window))
        if start + chunk_tokens >= len(words):
            break
    return chunks


def _normalise_text(text: str) -> str:
    return "\n".join(" ".join(line.split()) for line in (text or "").splitlines() if line.strip())
