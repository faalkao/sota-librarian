from pathlib import Path

import fitz
from sqlalchemy import select, text

from sota_librarian.acquisition.manual_ingest import ManualPDFIngestor
from sota_librarian.config import get_settings
from sota_librarian.db.models import (
    CanonicalPaper,
    Chunk,
    ExtractedDocument,
    Identifier,
    ManualPDFUpload,
    OrganisationalAccessRequest,
    PDFRecord,
    SearchRun,
)
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.index.fts import FTSIndexer
from sota_librarian.parse.pipeline import ParseIndexPipeline


def _settings(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")
    init_db(settings)
    return settings


def _make_pdf(path: Path, title: str = "A Foundation Model for Earth Observation") -> Path:
    doc = fitz.open()
    page = doc.new_page()
    text = (
        f"{title}\n"
        "Abstract\n"
        "This paper proposes a transformer foundation model for satellite imagery and remote sensing. "
        "DOI: 10.1000/example.\n"
        "Introduction\n"
        "Earth observation foundation models support land cover mapping, crop monitoring, and change detection.\n"
        "Methods\n"
        "We pretrain on Sentinel imagery using self-supervised learning.\n"
        "Results\n"
        "The model improves transfer performance across geospatial tasks.\n"
        "References\n"
        "Example Reference."
    )
    page.insert_text((72, 72), text, fontsize=10)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    doc.close()
    return path


def _seed_paper_and_run(settings, run_id="run_stage4_test"):
    with session_scope(settings) as session:
        session.add(
            SearchRun(
                run_id=run_id,
                topic="AI foundation models for Earth observation",
                profile="ai_fast_moving",
                config_hash="test",
                status="acquired_stage3",
                source_set="test",
            )
        )
        session.add(
            CanonicalPaper(
                paper_id="paper_stage4",
                canonical_title="A Foundation Model for Earth Observation",
                normalized_title="a foundation model for earth observation",
                year=2024,
                venue="arXiv",
                abstract="Foundation model for satellite imagery.",
            )
        )
        session.add(
            Identifier(
                identifier_id="ident_stage4_doi",
                paper_id="paper_stage4",
                id_type="doi",
                id_value="10.1000/example",
                source="test",
                confidence=1.0,
            )
        )
        session.add(
            OrganisationalAccessRequest(
                request_id="req_stage4",
                run_id=run_id,
                paper_id="paper_stage4",
                priority="Critical",
                title="A Foundation Model for Earth Observation",
                status="pending",
                reason_important="test",
            )
        )
    run_dir = settings.app.run_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "ranked_papers.csv").write_text(
        "paper_id,title,quality_tier,total_score\n"
        "paper_stage4,A Foundation Model for Earth Observation,A,0.9\n",
        encoding="utf-8",
    )
    return run_id


def test_manual_pdf_ingestion_matches_paper_and_updates_access_queue(monkeypatch, tmp_path):
    settings = _settings(monkeypatch, tmp_path)
    run_id = _seed_paper_and_run(settings)
    pdf_path = _make_pdf(tmp_path / "manual.pdf")

    result = ManualPDFIngestor(settings).ingest(
        file_path=pdf_path,
        run_id=run_id,
        paper_id="paper_stage4",
        notes="obtained through organisation",
    )

    assert result.status == "ingested"
    assert Path(result.stored_path).exists()
    with session_scope(settings) as session:
        pdf_count = len(list(session.scalars(select(PDFRecord))))
        upload_count = len(list(session.scalars(select(ManualPDFUpload))))
        request_status = session.scalar(select(OrganisationalAccessRequest.status).where(OrganisationalAccessRequest.request_id == "req_stage4"))
    assert pdf_count == 1
    assert upload_count == 1
    assert request_status == "uploaded"


def test_parse_pipeline_extracts_chunks_and_indexes_fts(monkeypatch, tmp_path):
    settings = _settings(monkeypatch, tmp_path)
    run_id = _seed_paper_and_run(settings)
    pdf_path = _make_pdf(tmp_path / "manual.pdf")
    ingest_result = ManualPDFIngestor(settings).ingest(file_path=pdf_path, run_id=run_id, paper_id="paper_stage4")

    manifest = ParseIndexPipeline(settings).parse(run_id=run_id)

    assert manifest["parsed_count"] == 1
    assert manifest["indexed_chunks"] >= 1
    with session_scope(settings) as session:
        chunks = list(session.scalars(select(Chunk).where(Chunk.paper_id == "paper_stage4")))
        docs = list(session.scalars(select(ExtractedDocument).where(ExtractedDocument.paper_id == "paper_stage4")))
        fts_rows = session.execute(text("SELECT count(*) FROM chunks_fts WHERE paper_id = :pid"), {"pid": "paper_stage4"}).scalar_one()
    assert chunks
    assert docs
    assert fts_rows == len(chunks)

    hits = FTSIndexer(settings).search("satellite", limit=5)
    assert hits
    assert hits[0]["paper_id"] == "paper_stage4"
