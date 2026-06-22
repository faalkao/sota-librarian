"""PDF validation helpers for Stage 4 parsing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF


@dataclass(slots=True)
class PDFValidationResult:
    path: Path
    valid: bool
    page_count: int
    reason: str


def validate_pdf(path: Path) -> PDFValidationResult:
    """Validate that a file is an openable PDF and report page count.

    This is deliberately conservative: a file may be a valid PDF but still
    extract poorly. Text-quality scoring happens in the parser stage.
    """

    if not path.exists():
        return PDFValidationResult(path=path, valid=False, page_count=0, reason="file_not_found")
    if path.stat().st_size == 0:
        return PDFValidationResult(path=path, valid=False, page_count=0, reason="empty_file")
    try:
        with fitz.open(path) as doc:
            if doc.page_count <= 0:
                return PDFValidationResult(path=path, valid=False, page_count=0, reason="zero_pages")
            return PDFValidationResult(path=path, valid=True, page_count=doc.page_count, reason="ok")
    except Exception as exc:  # noqa: BLE001 - return validation state rather than crashing caller
        return PDFValidationResult(path=path, valid=False, page_count=0, reason=str(exc))
