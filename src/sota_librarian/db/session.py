"""Database engine/session helpers."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from sota_librarian.config import Settings, ensure_runtime_directories
from sota_librarian.db.models import Base


def make_sqlite_url(db_path: Path) -> str:
    return f"sqlite:///{db_path}"


def get_engine(settings: Settings) -> Engine:
    ensure_runtime_directories(settings)
    return create_engine(make_sqlite_url(settings.app.db_path), future=True)


def init_db(settings: Settings) -> Path:
    """Create database tables and FTS virtual tables."""

    engine = get_engine(settings)
    Base.metadata.create_all(engine)

    # SQLAlchemy does not model SQLite FTS5 virtual tables cleanly here.
    # This table supports Stage 4 full-text indexing over chunks.
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    chunk_id UNINDEXED,
                    paper_id UNINDEXED,
                    section_type,
                    section_title,
                    text
                );
                """
            )
        )
    return settings.app.db_path


def get_session_factory(settings: Settings) -> sessionmaker[Session]:
    engine = get_engine(settings)
    return sessionmaker(bind=engine, future=True, expire_on_commit=False)


@contextmanager
def session_scope(settings: Settings) -> Iterator[Session]:
    """Transactional session scope."""

    SessionFactory = get_session_factory(settings)
    session = SessionFactory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
