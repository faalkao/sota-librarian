from pathlib import Path

from sqlalchemy import select

from sota_librarian.config import get_settings
from sota_librarian.db.models import SearchRun, TopicMonitor, UpdateEvent
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.monitor.diff import diff_fingerprints, load_paper_fingerprints
from sota_librarian.monitor.pipeline import MonitorPipeline


def _settings(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")
    init_db(settings)
    return settings


def _seed_run_with_candidates(settings, run_id="run_stage7_base"):
    with session_scope(settings) as session:
        session.add(
            SearchRun(
                run_id=run_id,
                topic="AI foundation models for Earth observation and remote sensing",
                profile="ai_fast_moving",
                config_hash="test",
                status="discovery_completed",
                source_set="test",
            )
        )
    run_dir = settings.app.run_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "candidate_papers.csv").write_text(
        "title,source,abstract,authors,year,publication_date,venue,doi,arxiv_id,semantic_scholar_id,openalex_id,crossref_id,pmid,pmcid,landing_url,pdf_url,citation_count,reference_count,is_open_access,oa_status,best_oa_pdf_url,license,raw_result_id\n"
        "Foundation Model for EO,arxiv,,Example Author,2024,,arXiv,10.1000/base,,,,,,,,,1,0,true,gold,,,raw1\n",
        encoding="utf-8",
    )
    return run_id


def test_diff_detects_new_paper(tmp_path):
    baseline_dir = tmp_path / "baseline"
    update_dir = tmp_path / "update"
    baseline_dir.mkdir()
    update_dir.mkdir()
    header = "title,source,year,doi\n"
    (baseline_dir / "candidate_papers.csv").write_text(header + "Paper A,arxiv,2024,10.1/a\n", encoding="utf-8")
    (update_dir / "candidate_papers.csv").write_text(
        header + "Paper A,arxiv,2024,10.1/a\nPaper B,openalex,2025,10.1/b\n", encoding="utf-8"
    )

    new, removed, unchanged = diff_fingerprints(
        load_paper_fingerprints(baseline_dir), load_paper_fingerprints(update_dir)
    )

    assert [paper.title for paper in new] == ["Paper B"]
    assert removed == []
    assert [paper.title for paper in unchanged] == ["Paper A"]


def test_monitor_add_persists_monitor(monkeypatch, tmp_path):
    settings = _settings(monkeypatch, tmp_path)
    run_id = _seed_run_with_candidates(settings)

    result = MonitorPipeline(settings).add_monitor(run_id=run_id, cadence="weekly")

    assert result.baseline_run_id == run_id
    assert Path(result.manifest_path).exists()
    with session_scope(settings) as session:
        monitors = list(session.scalars(select(TopicMonitor)))
    assert len(monitors) == 1
    assert monitors[0].cadence == "weekly"


def test_update_pipeline_writes_change_report(monkeypatch, tmp_path):
    settings = _settings(monkeypatch, tmp_path)
    baseline_run_id = _seed_run_with_candidates(settings)
    monitor = MonitorPipeline(settings).add_monitor(run_id=baseline_run_id, cadence="weekly")

    def fake_discover(self, topic, source_names, max_results=None):
        update_run_id = "run_stage7_update"
        with session_scope(settings) as session:
            session.add(
                SearchRun(
                    run_id=update_run_id,
                    topic=topic,
                    profile="ai_fast_moving",
                    config_hash="test",
                    status="discovery_completed",
                    source_set=",".join(source_names),
                )
            )
        run_dir = settings.app.run_dir / update_run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "candidate_papers.csv").write_text(
            "title,source,abstract,authors,year,publication_date,venue,doi,arxiv_id,semantic_scholar_id,openalex_id,crossref_id,pmid,pmcid,landing_url,pdf_url,citation_count,reference_count,is_open_access,oa_status,best_oa_pdf_url,license,raw_result_id\n"
            "Foundation Model for EO,arxiv,,Example Author,2024,,arXiv,10.1000/base,,,,,,,,,1,0,true,gold,,,raw1\n"
            "New Geospatial Foundation Model,openalex,,Example Author,2026,,Conference,10.1000/new,,,,,,,,,0,0,false,,,,raw2\n",
            encoding="utf-8",
        )
        return {"run_id": update_run_id}

    monkeypatch.setattr("sota_librarian.monitor.pipeline.DiscoveryService.discover", fake_discover)

    result = MonitorPipeline(settings).update(monitor_id=monitor.monitor_id, sources=["arxiv"], max_results=2)

    assert result.update_run_id == "run_stage7_update"
    assert result.new_count == 1
    assert Path(result.changed_report_path).exists()
    assert "New Geospatial Foundation Model" in Path(result.changed_report_path).read_text(encoding="utf-8")
    with session_scope(settings) as session:
        events = list(session.scalars(select(UpdateEvent)))
    assert any(event.event_type == "new_paper" for event in events)
