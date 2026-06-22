import csv
from pathlib import Path

from sqlalchemy import func, select

from sota_librarian.config import get_settings
from sota_librarian.db.models import CanonicalPaper, Identifier, PaperRole, QualityTier, RankingScore, SearchRun
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.ranking.pipeline import RankingPipeline


def test_stage2_ranking_pipeline_from_candidate_csv(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")
    init_db(settings)

    run_id = f"run_discover_test_{tmp_path.name}"
    run_dir = settings.app.run_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    with session_scope(settings) as session:
        session.add(
            SearchRun(
                run_id=run_id,
                topic="AI foundation models for Earth observation",
                profile="ai_fast_moving",
                config_hash="test",
                status="discovery_completed",
                source_set="arxiv,openalex",
            )
        )

    rows = [
        {
            "title": "A Foundation Model for Earth Observation",
            "source": "arxiv",
            "abstract": "We propose a transformer foundation model for satellite imagery and benchmark it.",
            "authors": "Jane Doe; John Smith",
            "year": "2024",
            "publication_date": "2024-01-01",
            "venue": "arXiv",
            "doi": "10.1000/eo-foundation",
            "arxiv_id": "2401.00001",
            "semantic_scholar_id": "",
            "openalex_id": "",
            "crossref_id": "",
            "pmid": "",
            "pmcid": "",
            "landing_url": "https://arxiv.org/abs/2401.00001",
            "pdf_url": "https://arxiv.org/pdf/2401.00001",
            "citation_count": "25",
            "reference_count": "30",
            "is_open_access": "true",
            "oa_status": "green",
            "best_oa_pdf_url": "",
            "license": "",
            "raw_result_id": "raw_1",
        },
        {
            "title": "A Foundation Model for Earth Observation",
            "source": "openalex",
            "abstract": "We propose a transformer foundation model for satellite imagery and benchmark it.",
            "authors": "Jane Doe; John Smith",
            "year": "2024",
            "publication_date": "2024-01-01",
            "venue": "arXiv",
            "doi": "10.1000/eo-foundation",
            "arxiv_id": "",
            "semantic_scholar_id": "",
            "openalex_id": "W123",
            "crossref_id": "",
            "pmid": "",
            "pmcid": "",
            "landing_url": "https://openalex.org/W123",
            "pdf_url": "",
            "citation_count": "27",
            "reference_count": "30",
            "is_open_access": "true",
            "oa_status": "green",
            "best_oa_pdf_url": "https://repo.example/paper.pdf",
            "license": "cc-by",
            "raw_result_id": "raw_2",
        },
        {
            "title": "Unrelated Medical Imaging Note",
            "source": "crossref",
            "abstract": "A short unrelated note.",
            "authors": "Someone Else",
            "year": "2020",
            "publication_date": "2020-01-01",
            "venue": "Unknown",
            "doi": "10.1000/unrelated",
            "arxiv_id": "",
            "semantic_scholar_id": "",
            "openalex_id": "",
            "crossref_id": "10.1000/unrelated",
            "pmid": "",
            "pmcid": "",
            "landing_url": "",
            "pdf_url": "",
            "citation_count": "0",
            "reference_count": "0",
            "is_open_access": "false",
            "oa_status": "closed",
            "best_oa_pdf_url": "",
            "license": "",
            "raw_result_id": "raw_3",
        },
    ]
    fieldnames = list(rows[0].keys())
    with (run_dir / "candidate_papers.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    manifest = RankingPipeline(settings).rank(run_id=run_id)
    assert manifest["candidate_count"] == 3
    assert manifest["canonical_paper_count"] == 2
    assert (run_dir / "ranked_papers.csv").exists()
    assert (run_dir / "deduplication_manifest.json").exists()

    ranked = list(csv.DictReader((run_dir / "ranked_papers.csv").open()))
    assert ranked[0]["role"] == "SOTA"
    assert ranked[0]["quality_tier"] in {"A", "B"}

    with session_scope(settings) as session:
        assert session.scalar(select(func.count()).select_from(CanonicalPaper)) == 2
        assert session.scalar(select(func.count()).select_from(Identifier)) >= 2
        assert session.scalar(select(func.count()).select_from(PaperRole)) == 2
        assert session.scalar(select(func.count()).select_from(QualityTier)) == 2
        assert session.scalar(select(func.count()).select_from(RankingScore)) == 2
