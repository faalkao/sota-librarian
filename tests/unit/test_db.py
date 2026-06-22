from sqlalchemy import inspect, text

from sota_librarian.config import get_settings
from sota_librarian.db.session import get_engine, init_db


def test_database_initialises(monkeypatch, tmp_path):
    monkeypatch.setenv("SOTA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SOTA_DB_PATH", str(tmp_path / "data" / "indexes" / "sqlite" / "test.db"))
    get_settings.cache_clear()
    settings = get_settings("configs/default.yaml")

    db_path = init_db(settings)
    engine = get_engine(settings)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    assert db_path.exists()
    assert "search_runs" in tables
    assert "canonical_papers" in tables
    assert "organisational_access_requests" in tables
    assert "manual_pdf_uploads" in tables
    assert "extracted_documents" in tables
    assert "sections" in tables
    assert "topic_monitors" in tables
    assert "update_events" in tables

    with engine.connect() as conn:
        result = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='chunks_fts'")
        ).fetchone()
    assert result is not None
