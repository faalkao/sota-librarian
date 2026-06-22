"""Manual PDF ingestion for organisation/user-provided papers."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from sota_librarian.acquisition.checksums import sha256_file
from sota_librarian.config import Settings
from sota_librarian.db.models import (
    CanonicalPaper,
    Identifier,
    ManualPDFUpload,
    OrganisationalAccessRequest,
    PDFRecord,
    SearchRun,
    utc_now_iso,
)
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.dedupe.matcher import new_id
from sota_librarian.parse.pymupdf_extract import extract_pdf
from sota_librarian.parse.validate_pdf import validate_pdf
from sota_librarian.ranking.features import title_similarity


@dataclass(slots=True)
class ManualIngestResult:
    run_id: str | None
    paper_id: str
    pdf_id: str
    upload_id: str
    original_path: str
    stored_path: str
    sha256: str
    match_method: str
    match_confidence: float
    status: str


class ManualPDFIngestor:
    """Attach an authorised/manual PDF to an existing canonical paper."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ingest(
        self,
        file_path: Path,
        run_id: str | None = "latest",
        paper_id: str | None = None,
        doi: str | None = None,
        title: str | None = None,
        notes: str | None = None,
    ) -> ManualIngestResult:
        init_db(self.settings)
        file_path = Path(file_path)
        validation = validate_pdf(file_path)
        if not validation.valid:
            raise FileNotFoundError(f"Invalid or unreadable PDF: {file_path} ({validation.reason})")
        checksum = sha256_file(file_path)
        resolved_run_id = self._resolve_run_id(run_id)

        extracted = extract_pdf(file_path)
        candidate_doi = (doi or extracted.doi or "").strip().lower() or None
        candidate_title = title or extracted.title
        paper, method, confidence = self._match_paper(
            paper_id=paper_id,
            doi=candidate_doi,
            title=candidate_title,
            run_id=resolved_run_id,
        )
        if not paper:
            raise ValueError(
                "Could not confidently match PDF to an existing canonical/access-queue paper. "
                "Provide --paper-id or --doi."
            )

        existing_pdf_id: str | None = None
        with session_scope(self.settings) as session:
            existing = session.scalar(select(PDFRecord).where(PDFRecord.sha256 == checksum))
            if existing:
                existing_pdf_id = existing.pdf_id
        if existing_pdf_id:
            pdf_id = existing_pdf_id
            stored_path = self._pdf_path_for_id(paper.paper_id, pdf_id)
        else:
            pdf_id = _new_id("pdf")
            stored_path = self._pdf_path_for_id(paper.paper_id, pdf_id)
            stored_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file_path, stored_path)
            with session_scope(self.settings) as session:
                session.add(
                    PDFRecord(
                        pdf_id=pdf_id,
                        paper_id=paper.paper_id,
                        local_path=str(stored_path),
                        source_url=str(file_path),
                        source_type="user_provided",
                        legal_basis="user_provided",
                        licence=None,
                        sha256=checksum,
                        file_size_bytes=stored_path.stat().st_size,
                        downloaded_at=utc_now_iso(),
                        user_provided=1,
                        non_redistributable=1 if self.settings.legal.mark_user_pdfs_non_redistributable else 0,
                    )
                )

        upload_id = _new_id("upload")
        with session_scope(self.settings) as session:
            session.add(
                ManualPDFUpload(
                    upload_id=upload_id,
                    run_id=resolved_run_id,
                    paper_id=paper.paper_id,
                    pdf_id=pdf_id,
                    original_path=str(file_path),
                    stored_path=str(stored_path),
                    sha256=checksum,
                    match_method=method,
                    match_confidence=confidence,
                    notes=notes,
                )
            )
            if resolved_run_id:
                requests = list(
                    session.scalars(
                        select(OrganisationalAccessRequest).where(
                            OrganisationalAccessRequest.run_id == resolved_run_id,
                            OrganisationalAccessRequest.paper_id == paper.paper_id,
                        )
                    )
                )
                for request in requests:
                    request.status = "uploaded"
                    request.updated_at = datetime.now(UTC).isoformat()

        return ManualIngestResult(
            run_id=resolved_run_id,
            paper_id=paper.paper_id,
            pdf_id=pdf_id,
            upload_id=upload_id,
            original_path=str(file_path),
            stored_path=str(stored_path),
            sha256=checksum,
            match_method=method,
            match_confidence=confidence,
            status="ingested",
        )

    def _match_paper(
        self,
        paper_id: str | None,
        doi: str | None,
        title: str | None,
        run_id: str | None,
    ) -> tuple[CanonicalPaper | None, str, float]:
        with session_scope(self.settings) as session:
            if paper_id:
                paper = session.scalar(select(CanonicalPaper).where(CanonicalPaper.paper_id == paper_id))
                if paper:
                    return _copy_paper(paper), "paper_id", 1.0
            if doi:
                ident = session.scalar(
                    select(Identifier).where(Identifier.id_type == "doi", Identifier.id_value == doi.lower())
                )
                if ident:
                    paper = session.scalar(select(CanonicalPaper).where(CanonicalPaper.paper_id == ident.paper_id))
                    if paper:
                        return _copy_paper(paper), "doi", 0.99
            if title:
                candidates = list(session.scalars(select(CanonicalPaper)))
                best: tuple[CanonicalPaper, float] | None = None
                for candidate in candidates:
                    score = title_similarity(title, candidate.canonical_title)
                    if best is None or score > best[1]:
                        best = (candidate, score)
                if best and best[1] >= 0.88:
                    return _copy_paper(best[0]), "title_similarity", float(best[1])

                # Access queue title can be more complete than canonical metadata.
                if run_id:
                    requests = list(
                        session.scalars(
                            select(OrganisationalAccessRequest).where(
                                OrganisationalAccessRequest.run_id == run_id
                            )
                        )
                    )
                    best_req: tuple[OrganisationalAccessRequest, float] | None = None
                    for request in requests:
                        if not request.title:
                            continue
                        score = title_similarity(title, request.title)
                        if best_req is None or score > best_req[1]:
                            best_req = (request, score)
                    if best_req and best_req[1] >= 0.88:
                        paper = session.scalar(select(CanonicalPaper).where(CanonicalPaper.paper_id == best_req[0].paper_id))
                        if paper:
                            return _copy_paper(paper), "access_queue_title_similarity", float(best_req[1])
        return None, "no_match", 0.0

    def _resolve_run_id(self, run_id: str | None) -> str | None:
        if not run_id:
            return None
        with session_scope(self.settings) as session:
            if run_id != "latest":
                run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            else:
                run = session.scalar(
                    select(SearchRun)
                    .where(SearchRun.status.in_(["acquired_stage3", "parsed_indexed_stage4", "ranked_stage2"]))
                    .order_by(SearchRun.created_at.desc())
                )
            return run.run_id if run else None

    def _pdf_path_for_id(self, paper_id: str, pdf_id: str) -> Path:
        return self.settings.app.data_dir / "library" / "uploads" / paper_id / f"{pdf_id}.pdf"


def _copy_paper(p: CanonicalPaper) -> CanonicalPaper:
    return CanonicalPaper(
        paper_id=p.paper_id,
        canonical_title=p.canonical_title,
        normalized_title=p.normalized_title,
        year=p.year,
        publication_date=p.publication_date,
        venue=p.venue,
        abstract=p.abstract,
        paper_type=p.paper_type,
        language=p.language,
        is_retracted=p.is_retracted,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"
