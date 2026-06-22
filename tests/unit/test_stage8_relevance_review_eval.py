from pathlib import Path

from sqlalchemy import select

from sota_librarian.config import get_settings
from sota_librarian.db.models import CanonicalPaper, TopicPaperLink, TopicReviewDecision
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.eval.golden_topics import evaluate_topic
from sota_librarian.eval.missed_papers import missed_diagnostics
from sota_librarian.relevance.scoring import score_paper_for_topic
from sota_librarian.relevance.review_queue import add_review_decision
from sota_librarian.topic.ranking import run_topic_ranking
from sota_librarian.topic.workspace import TopicWorkspaceService


def _settings(tmp_path, monkeypatch):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "sota.db"))
    get_settings.cache_clear()
    settings = get_settings()
    init_db(settings)
    return settings


def test_low_emission_rice_scoring_penalises_non_rice(tmp_path, monkeypatch):
    settings = _settings(tmp_path, monkeypatch)
    topic = TopicWorkspaceService(settings).create_topic("Effectively Scale Sustainable Low-Emission Rice Systems")
    svc = TopicWorkspaceService(settings)
    tw = svc.get_topic(topic.topic_id)
    good = CanonicalPaper(paper_id="p_good", canonical_title="Alternate wetting and drying reduces methane emissions in rice", normalized_title="alternate wetting drying reduces methane emissions rice", year=2024, abstract="Field evidence from rice paddy systems shows AWD can reduce methane emissions with adoption and MRV implications.")
    bad = CanonicalPaper(paper_id="p_bad", canonical_title="Livestock methane mitigation in cattle systems", normalized_title="livestock methane mitigation cattle systems", year=2024, abstract="Enteric methane from livestock and cattle feed additives.")
    good_score = score_paper_for_topic(settings, tw, good)
    bad_score = score_paper_for_topic(settings, tw, bad)
    assert good_score.final_relevance_score > bad_score.final_relevance_score
    assert bad_score.negative_term_penalty > 0


def test_review_decision_changes_topic_ranking(tmp_path, monkeypatch):
    settings = _settings(tmp_path, monkeypatch)
    topic = TopicWorkspaceService(settings).create_topic("Effectively Scale Sustainable Low-Emission Rice Systems")
    with session_scope(settings) as session:
        session.add(CanonicalPaper(paper_id="p1", canonical_title="AWD rice methane MRV adoption in Vietnam", normalized_title="awd rice methane mrv adoption vietnam", year=2024, abstract="Rice methane mitigation, MRV, scaling and farmer adoption in Vietnam."))
        session.add(TopicPaperLink(topic_paper_link_id="tpl1", topic_id=topic.topic_id, paper_id="p1"))
    first = run_topic_ranking(settings, topic.topic_id)
    score_before = first["ranked_count"]
    add_review_decision(settings, topic.topic_id, "p1", "boost", "Central evidence")
    second = run_topic_ranking(settings, topic.topic_id)
    assert second["ranked_count"] == score_before
    with session_scope(settings) as session:
        decisions = session.scalars(select(TopicReviewDecision).where(TopicReviewDecision.topic_id == topic.topic_id)).all()
        assert decisions[0].decision == "boost"


def test_golden_evaluation_and_missed_diagnostics(tmp_path, monkeypatch):
    settings = _settings(tmp_path, monkeypatch)
    topic = TopicWorkspaceService(settings).create_topic("Effectively Scale Sustainable Low-Emission Rice Systems")
    with session_scope(settings) as session:
        session.add(CanonicalPaper(paper_id="pseed", canonical_title="Alternate wetting and drying irrigation for reducing methane emissions from rice cultivation", normalized_title="alternate wetting drying irrigation reducing methane emissions rice cultivation", year=2020, abstract="AWD rice methane."))
        session.add(TopicPaperLink(topic_paper_link_id="tplseed", topic_id=topic.topic_id, paper_id="pseed"))
    run_topic_ranking(settings, topic.topic_id)
    golden = Path("tests/fixtures/golden_topics/low_emission_rice.yaml")
    result = evaluate_topic(settings, topic.topic_id, golden)
    assert result.output_path.exists()
    diagnostics = missed_diagnostics(settings, topic.topic_id, golden)
    assert Path(diagnostics["csv"]).exists()
