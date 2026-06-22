from pathlib import Path

from sqlalchemy import select

from sota_librarian.config import get_settings
from sota_librarian.db.models import CanonicalPaper, Chunk, RankingScore, ResearchStrategyReport, SearchRun
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.index.fts import FTSIndexer
from sota_librarian.strategy.pipeline import StrategyPipeline


def _settings(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")
    init_db(settings)
    return settings


def _seed_strategy_run(settings):
    run_id = "run_stage6_test"
    with session_scope(settings) as session:
        session.add(
            SearchRun(
                run_id=run_id,
                topic="AI foundation models for Earth observation",
                profile="ai_fast_moving",
                config_hash="test",
                status="parsed_indexed_stage4",
                source_set="test",
            )
        )
        session.add(
            CanonicalPaper(
                paper_id="paper_strategy_1",
                canonical_title="A Foundation Model for Earth Observation",
                normalized_title="a foundation model for earth observation",
                year=2024,
                venue="arXiv",
                abstract="Foundation model for satellite imagery.",
            )
        )
        session.add(
            RankingScore(
                ranking_id="rank_strategy_1",
                run_id=run_id,
                paper_id="paper_strategy_1",
                total_score=0.93,
                topical_relevance=0.95,
                methodological_importance=0.85,
                benchmark_relevance=0.30,
                real_world_relevance=0.40,
            )
        )
        session.add(
            Chunk(
                chunk_id="chunk_strategy_1",
                paper_id="paper_strategy_1",
                pdf_id=None,
                section_type="methods",
                section_title="Methods",
                page_start=3,
                page_end=4,
                text=(
                    "The paper proposes a transformer foundation model for Earth observation. "
                    "It uses self-supervised pretraining on Sentinel satellite imagery. "
                    "A limitation is domain shift across geographic regions, which requires future work. "
                    "The model supports operational monitoring and real-world applications."
                ),
                token_count=45,
                evidence_id="paper_strategy_1:p3-4:methods:chunk001",
            )
        )
    run_dir = settings.app.run_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "ranked_papers.csv").write_text(
        "rank,paper_id,title,authors,year,venue,doi,role,quality_tier,total_score,topical_relevance,methodological_importance,benchmark_relevance,dataset_relevance,review_value,critique_value,real_world_relevance,score_explanation\n"
        "1,paper_strategy_1,A Foundation Model for Earth Observation,Example Author,2024,arXiv,10.1000/example,method,A,0.93,0.95,0.85,0.30,0.0,0.0,0.0,0.40,strong method paper\n",
        encoding="utf-8",
    )
    (run_dir / "critical_missing_papers.csv").write_text(
        "priority,paper_id,title,status\nCritical,missing_1,Important Missing Paper,pending\n",
        encoding="utf-8",
    )
    FTSIndexer(settings).rebuild(paper_ids=["paper_strategy_1"])
    return run_id


def test_strategy_pipeline_generates_reports(monkeypatch, tmp_path):
    settings = _settings(monkeypatch, tmp_path)
    run_id = _seed_strategy_run(settings)

    result = StrategyPipeline(settings).generate(run_id=run_id)

    assert result.ranked_papers == 1
    assert result.evidence_snippets >= 1
    assert result.access_queue_items == 1
    assert Path(result.literature_brief_path).exists()
    assert Path(result.proposal_pack_path).exists()
    assert Path(result.manifest_path).exists()
    strategy_dir = Path(result.output_dir)
    assert (strategy_dir / "methods_comparison_table.csv").exists()
    assert (strategy_dir / "dataset_benchmark_table.csv").exists()
    brief = Path(result.literature_brief_path).read_text(encoding="utf-8")
    assert "Evidence-Grounded Literature Brief" in brief
    assert "domain shift" in (strategy_dir / "research_gaps.md").read_text(encoding="utf-8").lower()
    with session_scope(settings) as session:
        reports = list(session.scalars(select(ResearchStrategyReport).where(ResearchStrategyReport.run_id == run_id)))
    assert reports
