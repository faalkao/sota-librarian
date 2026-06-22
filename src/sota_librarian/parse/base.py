"""Placeholder document parsing interfaces for Stage 4."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ParsedDocument:
    paper_id: str
    text_path: Path | None
    text_quality: float


class DocumentParser:
    """Stage 4 will implement PDF validation, text extraction, OCR, and chunking."""

    def parse(self, pdf_path: Path, paper_id: str) -> ParsedDocument:
        raise NotImplementedError("Document parsing is implemented in Stage 4.")
