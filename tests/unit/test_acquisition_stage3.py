import csv
from pathlib import Path

import httpx
from sqlalchemy import func, select

from sota_librarian.acquisition.downloader import PDFDownloader
from sota_librarian.acquisition.pipeline import AcquisitionPipeline
from sota_librarian.acquisition.source_validation import classify_pdf_source
from sota_librarian.config import get_settings
from sota_librarian.db.models import LegalAccessStatus, OrganisationalAccessRequest, PDFRecord, SearchRun
from sota_librarian.db.session import init_db, session_scope


def test_classify_arxiv_pdf_as_allowed_preprint():
    result = classify_pdf_source(
        "https://arxiv.org/pdf/2401.00001",
        arxiv_id="2401.00001",
        allowed_legal_sources=["preprint_server", "unpaywall"],
        disallowed_sources=["scihub", "shadow_library"],
    )
    assert result.allowed is True
    assert result.source_type == "preprint_server"


def test_classify_shadow_library_as_disallowed():
    result = classify_pdf_source(
        "https://sci-hub.example/10.1000/x.pdf",
        allowed_legal_sources=["unpaywall"],
        disallowed_sources=["scihub", "shadow_library"],
    )
    assert result.allowed is False
    assert result.source_type == "disallowed"


def test_stage3_acquisition_download_and_queue(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")
    init_db(settings)

    run_id = "run_stage3_test"
    run_dir = settings.app.run_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    with session_scope(settings) as session:
        session.add(
            SearchRun(
                run_id=run_id,
                topic="AI foundation models for Earth observation",
                profile="ai_fast_moving",
                config_hash="test",
                status="ranked_stage2",
                source_set="arxiv,openalex",
            )
        )

    canonical_rows = [
        {
            "paper_id": "paper_download",
            "canonical_title": "A Foundation Model for Earth Observation",
            "normalized_title": "a foundation model for earth observation",
            "authors": "Jane Doe; John Smith",
            "year": "2024",
            "publication_date": "2024-01-01",
            "venue": "arXiv",
            "abstract": "We propose a transformer foundation model for satellite imagery.",
            "doi": "10.1000/eo-foundation",
            "arxiv_id": "2401.00001",
            "semantic_scholar_id": "S2A",
            "openalex_id": "W1",
            "crossref_id": "",
            "pmid": "",
            "pmcid": "",
            "sources": "arxiv; openalex",
            "citation_count": "25",
            "is_open_access": "true",
            "best_pdf_url": "https://arxiv.org/pdf/2401.00001",
            "candidate_rows": "0; 1",
            "merge_reasons": "same_doi",
        },
        {
            "paper_id": "paper_queue",
            "canonical_title": "Important Closed Benchmark Paper",
            "normalized_title": "important closed benchmark paper",
            "authors": "Alex Author",
            "year": "2023",
            "publication_date": "2023-01-01",
            "venue": "Important Journal",
            "abstract": "A benchmark paper without legal full text in metadata.",
            "doi": "10.1000/closed",
            "arxiv_id": "",
            "semantic_scholar_id": "S2B",
            "openalex_id": "W2",
            "crossref_id": "10.1000/closed",
            "pmid": "",
            "pmcid": "",
            "sources": "crossref",
            "citation_count": "50",
            "is_open_access": "false",
            "best_pdf_url": "",
            "candidate_rows": "2",
            "merge_reasons": "singleton",
        },
    ]
    ranked_rows = [
        {
            "rank": "1",
            "paper_id": "paper_download",
            "title": "A Foundation Model for Earth Observation",
            "authors": "Jane Doe; John Smith",
            "year": "2024",
            "venue": "arXiv",
            "doi": "10.1000/eo-foundation",
            "arxiv_id": "2401.00001",
            "semantic_scholar_id": "S2A",
            "openalex_id": "W1",
            "role": "SOTA",
            "role_confidence": "0.90",
            "quality_tier": "A",
            "quality_score": "0.85",
            "total_score": "0.82",
            "topical_relevance": "0.9",
            "semantic_similarity": "0.9",
            "recency": "0.9",
            "citation_influence": "0.5",
            "citation_acceleration": "0.5",
            "venue_quality": "0.7",
            "methodological_importance": "1.0",
            "benchmark_relevance": "0.7",
            "dataset_relevance": "0.2",
            "review_value": "0.1",
            "critique_value": "0.1",
            "reproducibility": "0.4",
            "code_data": "0.3",
            "oa_availability": "1.0",
            "diversity": "0.5",
            "real_world_relevance": "0.4",
            "score_explanation": "role=SOTA; tier=A",
        },
        {
            "rank": "2",
            "paper_id": "paper_queue",
            "title": "Important Closed Benchmark Paper",
            "authors": "Alex Author",
            "year": "2023",
            "venue": "Important Journal",
            "doi": "10.1000/closed",
            "arxiv_id": "",
            "semantic_scholar_id": "S2B",
            "openalex_id": "W2",
            "role": "benchmark",
            "role_confidence": "0.80",
            "quality_tier": "A",
            "quality_score": "0.80",
            "total_score": "0.75",
            "topical_relevance": "0.8",
            "semantic_similarity": "0.8",
            "recency": "0.8",
            "citation_influence": "0.6",
            "citation_acceleration": "0.4",
            "venue_quality": "0.8",
            "methodological_importance": "0.7",
            "benchmark_relevance": "1.0",
            "dataset_relevance": "0.5",
            "review_value": "0.1",
            "critique_value": "0.1",
            "reproducibility": "0.3",
            "code_data": "0.3",
            "oa_availability": "0.2",
            "diversity": "0.5",
            "real_world_relevance": "0.4",
            "score_explanation": "role=benchmark; tier=A",
        },
    ]

    _write_csv(run_dir / "canonical_papers.csv", canonical_rows)
    _write_csv(run_dir / "ranked_papers.csv", ranked_rows)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4\nmock pdf\n%%EOF")

    downloader = PDFDownloader(settings, transport=httpx.MockTransport(handler))
    manifest = AcquisitionPipeline(settings, downloader=downloader).acquire(run_id=run_id)

    assert manifest["downloaded_count"] == 1
    assert manifest["queued_count"] == 1
    assert (run_dir / "legal_download_manifest.json").exists()
    assert (run_dir / "critical_missing_papers.csv").exists()
    assert (run_dir / "organisational_access_queue.md").exists()
    assert (run_dir / "library_request_batch.bib").exists()
    assert (run_dir / "manual_upload_manifest_template.csv").exists()

    with session_scope(settings) as session:
        assert session.scalar(select(func.count()).select_from(PDFRecord)) == 1
        assert session.scalar(select(func.count()).select_from(OrganisationalAccessRequest)) == 1
        assert session.scalar(select(func.count()).select_from(LegalAccessStatus)) == 2


def _write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
