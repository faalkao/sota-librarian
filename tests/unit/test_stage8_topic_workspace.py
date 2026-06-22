from pathlib import Path

from sqlalchemy import select

from sota_librarian.config import get_settings
from sota_librarian.db.models import CanonicalPaper, TopicPaperLink, TopicWorkspace
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.topic.high_recall_planner import build_low_emission_rice_query_plan
from sota_librarian.topic.workspace import TopicWorkspaceService


def _settings(tmp_path, monkeypatch):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "sota.db"))
    get_settings.cache_clear()
    settings = get_settings()
    init_db(settings)
    return settings


def test_topic_workspace_create_list_show_switch(tmp_path, monkeypatch):
    settings = _settings(tmp_path, monkeypatch)
    svc = TopicWorkspaceService(settings)
    result = svc.create_topic("Effectively Scale Sustainable Low-Emission Rice Systems")
    assert result.manifest_path.exists()
    assert result.query_plan_path.exists()
    assert "low_emission" in result.workspace_dir.name
    topics = svc.list_topics()
    assert len(topics) == 1
    shown = svc.get_topic(result.topic_id)
    assert shown.topic == "Effectively Scale Sustainable Low-Emission Rice Systems"
    active = svc.switch_topic(result.topic_id)
    assert active["topic_id"] == result.topic_id


def test_same_paper_can_link_to_multiple_topics_without_duplicate(tmp_path, monkeypatch):
    settings = _settings(tmp_path, monkeypatch)
    svc = TopicWorkspaceService(settings)
    a = svc.create_topic("Effectively Scale Sustainable Low-Emission Rice Systems")
    b = svc.create_topic("MRV for methane mitigation in agriculture")
    paper_id = "paper_stage8_shared"
    with session_scope(settings) as session:
        session.add(CanonicalPaper(paper_id=paper_id, canonical_title="AWD reduces methane in rice", normalized_title="awd reduces methane in rice", year=2024, abstract="Rice methane and AWD MRV evidence."))
    svc.link_paper(a.topic_id, paper_id)
    svc.link_paper(b.topic_id, paper_id)
    with session_scope(settings) as session:
        papers = session.scalars(select(CanonicalPaper).where(CanonicalPaper.paper_id == paper_id)).all()
        links = session.scalars(select(TopicPaperLink).where(TopicPaperLink.paper_id == paper_id)).all()
        assert len(papers) == 1
        assert len(links) == 2


def test_high_recall_query_plan_contains_low_emission_rice_families():
    plan = build_low_emission_rice_query_plan("Effectively Scale Sustainable Low-Emission Rice Systems")
    families = {q.family for q in plan.query_families}
    assert "awd_water_management" in families
    assert "mrv_ghg_accounting" in families
    assert "scaling_adoption_economics_policy" in families
    assert any("Vietnam" in q for q in plan.source_specific_queries["openalex"])
    assert "livestock methane" in plan.exclusion_terms
