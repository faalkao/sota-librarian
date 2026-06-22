from pathlib import Path

from sqlalchemy import select

from sota_librarian.config import get_settings
from sota_librarian.db.models import CanonicalPaper, Chunk, RankingScore, SearchRun, SynthesisOutput
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.index.fts import FTSIndexer
from sota_librarian.rag.pipeline import AskPipeline
from sota_librarian.rag.question_classifier import classify_question


def _settings(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")
    init_db(settings)
    return settings


def _seed_indexed_run(settings):
    run_id = "run_stage5_test"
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
                paper_id="paper_stage5",
                canonical_title="A Foundation Model for Earth Observation",
                normalized_title="a foundation model for earth observation",
                year=2024,
                venue="arXiv",
                abstract="Foundation model for satellite imagery.",
            )
        )
        session.add(
            RankingScore(
                ranking_id="rank_stage5",
                run_id=run_id,
                paper_id="paper_stage5",
                total_score=0.92,
                topical_relevance=0.95,
                methodological_importance=0.8,
            )
        )
        session.add(
            Chunk(
                chunk_id="chunk_stage5_1",
                paper_id="paper_stage5",
                pdf_id=None,
                section_type="methods",
                section_title="Methods",
                page_start=4,
                page_end=5,
                char_start=0,
                char_end=280,
                text=(
                    "The paper proposes a transformer foundation model for Earth observation. "
                    "It pretrains on Sentinel satellite imagery using self-supervised learning. "
                    "The model supports land cover mapping and change detection."
                ),
                token_count=28,
                evidence_id="paper_stage5:manual:p4-5:chunk0001",
            )
        )
    run_dir = settings.app.run_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "ranked_papers.csv").write_text(
        "paper_id,title,quality_tier,total_score\n"
        "paper_stage5,A Foundation Model for Earth Observation,A,0.92\n",
        encoding="utf-8",
    )
    FTSIndexer(settings).rebuild(paper_ids=["paper_stage5"])
    return run_id


def test_question_classifier_methods():
    result = classify_question("What methods are used for Earth observation foundation models?")
    assert result.question_type == "method_comparison"
    assert "methods" in result.section_preferences


def test_ask_pipeline_builds_answer_with_evidence(monkeypatch, tmp_path):
    settings = _settings(monkeypatch, tmp_path)
    run_id = _seed_indexed_run(settings)

    result = AskPipeline(settings).ask(
        question="What method is used for Earth observation foundation models?",
        run_id=run_id,
        top_k=5,
    )

    assert result.evidence_count >= 1
    assert result.citation_support_rate == 1.0
    assert Path(result.answer_path).exists()
    assert Path(result.evidence_pack_path).exists()
    answer_text = Path(result.answer_path).read_text(encoding="utf-8")
    assert "E1" in answer_text
    assert "foundation model" in answer_text.lower()
    with session_scope(settings) as session:
        outputs = list(session.scalars(select(SynthesisOutput).where(SynthesisOutput.run_id == run_id)))
    assert outputs
