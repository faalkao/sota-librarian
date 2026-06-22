"""Stage 4 PDF parsing and indexing pipeline."""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete, select

from sota_librarian.config import Settings
from sota_librarian.db.models import (
    Chunk,
    ErrorWarning,
    ExtractedDocument,
    PDFRecord,
    SearchRun,
    Section,
    utc_now_iso,
)
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.index.fts import FTSIndexer
from sota_librarian.parse.chunker import ChunkRecord, chunk_extracted_pdf, infer_section, text_quality_score
from sota_librarian.parse.pymupdf_extract import extract_pdf
from sota_librarian.parse.validate_pdf import validate_pdf


@dataclass(slots=True)
class ParsedPDFOutcome:
    pdf_id: str
    paper_id: str
    status: str
    page_count: int
    chunk_count: int
    text_quality_score: float
    full_text_path: str | None
    chunks_path: str | None
    reason: str


class ParseIndexPipeline:
    """Parse downloaded/user-provided PDFs and create local search chunks."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def parse(self, run_id: str | None = None) -> dict:
        init_db(self.settings)
        run = self._resolve_run(run_id)
        run_dir = self.settings.app.run_dir / run.run_id
        pdfs = self._pdfs_for_run(run.run_id, run_dir)
        outcomes: list[ParsedPDFOutcome] = []

        for pdf in pdfs:
            try:
                outcomes.append(self._parse_pdf(pdf))
            except Exception as exc:  # noqa: BLE001 - parsing should be resumable
                outcomes.append(
                    ParsedPDFOutcome(
                        pdf_id=pdf.pdf_id,
                        paper_id=pdf.paper_id,
                        status="failed",
                        page_count=0,
                        chunk_count=0,
                        text_quality_score=0.0,
                        full_text_path=None,
                        chunks_path=None,
                        reason=str(exc),
                    )
                )
                self._persist_error(run.run_id, pdf.paper_id, f"PDF parse failed: {exc}")

        paper_ids = sorted({o.paper_id for o in outcomes if o.status == "parsed"})
        index_result = FTSIndexer(self.settings).rebuild(paper_ids=paper_ids) if paper_ids else None
        outputs = self._write_outputs(run_dir, outcomes, index_result.indexed_chunks if index_result else 0)
        with session_scope(self.settings) as session:
            db_run = session.scalar(select(SearchRun).where(SearchRun.run_id == run.run_id))
            if db_run:
                db_run.status = "parsed_indexed_stage4"
                db_run.completed_at = datetime.now(UTC).isoformat()

        manifest = {
            "run_id": run.run_id,
            "topic": run.topic,
            "stage": "stage4_parse_index",
            "created_at": datetime.now(UTC).isoformat(),
            "pdfs_considered": len(pdfs),
            "parsed_count": sum(1 for o in outcomes if o.status == "parsed"),
            "failed_count": sum(1 for o in outcomes if o.status == "failed"),
            "indexed_chunks": index_result.indexed_chunks if index_result else 0,
            "outputs": outputs,
        }
        (run_dir / "stage4_parse_index_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest

    def index(self, run_id: str | None = None) -> dict:
        init_db(self.settings)
        run = self._resolve_run(run_id, statuses=["parsed_indexed_stage4", "acquired_stage3"])
        run_dir = self.settings.app.run_dir / run.run_id
        paper_ids = self._paper_ids_from_run_files(run_dir)
        result = FTSIndexer(self.settings).rebuild(paper_ids=paper_ids)
        manifest = {
            "run_id": run.run_id,
            "stage": "stage4_reindex",
            "created_at": datetime.now(UTC).isoformat(),
            "paper_count": len(paper_ids),
            "indexed_chunks": result.indexed_chunks,
        }
        (run_dir / "stage4_index_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest

    def _parse_pdf(self, pdf: PDFRecord) -> ParsedPDFOutcome:
        path = Path(pdf.local_path)
        validation = validate_pdf(path)
        if not validation.valid:
            return ParsedPDFOutcome(
                pdf_id=pdf.pdf_id,
                paper_id=pdf.paper_id,
                status="failed",
                page_count=0,
                chunk_count=0,
                text_quality_score=0.0,
                full_text_path=None,
                chunks_path=None,
                reason=f"invalid_pdf: {validation.reason}",
            )

        extracted = extract_pdf(path)
        full_text = extracted.full_text
        quality = text_quality_score(full_text, extracted.page_count)
        chunks = chunk_extracted_pdf(
            extracted,
            chunk_tokens=self.settings.parsing.chunk_tokens,
            overlap_tokens=self.settings.parsing.chunk_overlap_tokens,
        )
        doc_id = _new_id("doc")
        out_dir = self.settings.app.data_dir / "library" / "extracted" / pdf.paper_id / pdf.pdf_id
        out_dir.mkdir(parents=True, exist_ok=True)
        full_text_path = out_dir / "extracted_text.txt"
        chunks_path = out_dir / "chunks.jsonl"
        structured_path = out_dir / "structured_doc.json"
        full_text_path.write_text(full_text, encoding="utf-8")
        chunks_path.write_text("\n".join(json.dumps(asdict(c), ensure_ascii=False) for c in chunks), encoding="utf-8")
        structured_path.write_text(
            json.dumps(
                {
                    "pdf_id": pdf.pdf_id,
                    "paper_id": pdf.paper_id,
                    "title": extracted.title,
                    "author": extracted.author,
                    "doi": extracted.doi,
                    "page_count": extracted.page_count,
                    "text_quality_score": quality,
                    "chunks": len(chunks),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        with session_scope(self.settings) as session:
            session.execute(delete(Chunk).where(Chunk.pdf_id == pdf.pdf_id))
            session.execute(delete(Section).where(Section.doc_id.in_(select(ExtractedDocument.doc_id).where(ExtractedDocument.pdf_id == pdf.pdf_id))))
            session.execute(delete(ExtractedDocument).where(ExtractedDocument.pdf_id == pdf.pdf_id))
            session.add(
                ExtractedDocument(
                    doc_id=doc_id,
                    paper_id=pdf.paper_id,
                    pdf_id=pdf.pdf_id,
                    extraction_method="pymupdf",
                    text_quality_score=quality,
                    page_count=extracted.page_count,
                    full_text_path=str(full_text_path),
                    structured_json_path=str(structured_path),
                )
            )
            section_ids: dict[tuple[str, str | None, int], str] = {}
            for idx, chunk in enumerate(chunks, start=1):
                section_key = (chunk.section_type, chunk.section_title, chunk.page_start)
                section_id = section_ids.get(section_key)
                if not section_id:
                    section_id = _new_id("sec")
                    section_ids[section_key] = section_id
                    session.add(
                        Section(
                            section_id=section_id,
                            doc_id=doc_id,
                            paper_id=pdf.paper_id,
                            section_type=chunk.section_type,
                            section_title=chunk.section_title,
                            page_start=chunk.page_start,
                            page_end=chunk.page_end,
                            char_start=chunk.char_start,
                            char_end=chunk.char_end,
                        )
                    )
                chunk_id = _new_id("chunk")
                evidence_id = f"{pdf.paper_id}:{pdf.pdf_id}:p{chunk.page_start}-{chunk.page_end}:chunk{idx:04d}"
                session.add(
                    Chunk(
                        chunk_id=chunk_id,
                        paper_id=pdf.paper_id,
                        pdf_id=pdf.pdf_id,
                        section_type=chunk.section_type,
                        section_title=chunk.section_title,
                        page_start=chunk.page_start,
                        page_end=chunk.page_end,
                        char_start=chunk.char_start,
                        char_end=chunk.char_end,
                        text=chunk.text,
                        token_count=chunk.token_count,
                        evidence_id=evidence_id,
                    )
                )
        return ParsedPDFOutcome(
            pdf_id=pdf.pdf_id,
            paper_id=pdf.paper_id,
            status="parsed",
            page_count=extracted.page_count,
            chunk_count=len(chunks),
            text_quality_score=quality,
            full_text_path=str(full_text_path),
            chunks_path=str(chunks_path),
            reason="ok",
        )

    def _resolve_run(self, run_id: str | None, statuses: list[str] | None = None) -> SearchRun:
        statuses = statuses or ["acquired_stage3", "parsed_indexed_stage4"]
        with session_scope(self.settings) as session:
            if run_id and run_id != "latest":
                run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            else:
                run = session.scalar(
                    select(SearchRun).where(SearchRun.status.in_(statuses)).order_by(SearchRun.created_at.desc())
                )
            if not run:
                raise FileNotFoundError("No Stage 3 acquired run found. Run 'sota acquire' first or ingest a PDF into a run.")
            return SearchRun(
                run_id=run.run_id,
                topic=run.topic,
                profile=run.profile,
                config_hash=run.config_hash,
                created_at=run.created_at,
                completed_at=run.completed_at,
                status=run.status,
                source_set=run.source_set,
                notes=run.notes,
            )

    def _pdfs_for_run(self, run_id: str, run_dir: Path) -> list[PDFRecord]:
        paper_ids = self._paper_ids_from_run_files(run_dir)
        with session_scope(self.settings) as session:
            stmt = select(PDFRecord)
            if paper_ids:
                stmt = stmt.where(PDFRecord.paper_id.in_(paper_ids))
            records = list(session.scalars(stmt))
            return [
                PDFRecord(
                    pdf_id=r.pdf_id,
                    paper_id=r.paper_id,
                    local_path=r.local_path,
                    source_url=r.source_url,
                    source_type=r.source_type,
                    legal_basis=r.legal_basis,
                    licence=r.licence,
                    sha256=r.sha256,
                    file_size_bytes=r.file_size_bytes,
                    downloaded_at=r.downloaded_at,
                    user_provided=r.user_provided,
                    non_redistributable=r.non_redistributable,
                )
                for r in records
            ]

    def _paper_ids_from_run_files(self, run_dir: Path) -> list[str]:
        for filename in ["ranked_papers.csv", "canonical_papers.csv", "critical_missing_papers.csv"]:
            path = run_dir / filename
            if path.exists():
                with path.open("r", encoding="utf-8", newline="") as f:
                    return sorted({row["paper_id"] for row in csv.DictReader(f) if row.get("paper_id")})
        return []

    def _write_outputs(self, run_dir: Path, outcomes: list[ParsedPDFOutcome], indexed_chunks: int) -> dict[str, str | int]:
        parsed_csv = run_dir / "parsed_pdfs.csv"
        fieldnames = [
            "pdf_id",
            "paper_id",
            "status",
            "page_count",
            "chunk_count",
            "text_quality_score",
            "full_text_path",
            "chunks_path",
            "reason",
        ]
        with parsed_csv.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for outcome in outcomes:
                writer.writerow(asdict(outcome))
        return {"parsed_pdfs": str(parsed_csv), "indexed_chunks": indexed_chunks}

    def _persist_error(self, run_id: str, paper_id: str, message: str) -> None:
        with session_scope(self.settings) as session:
            session.add(
                ErrorWarning(
                    event_id=_new_id("err"),
                    run_id=run_id,
                    module="parse",
                    severity="warning",
                    paper_id=paper_id,
                    message=message,
                    detail=None,
                )
            )


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"
