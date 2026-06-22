"""SQLite FTS5 indexing for parsed chunks."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, select, text

from sota_librarian.config import Settings
from sota_librarian.db.models import Chunk
from sota_librarian.db.session import init_db, session_scope


@dataclass(slots=True)
class FTSIndexResult:
    indexed_chunks: int
    paper_ids: list[str]


class FTSIndexer:
    """Rebuild FTS rows for a selected paper set.

    The canonical chunk records live in the normal ``chunks`` table; ``chunks_fts``
    is a derived index and can safely be rebuilt.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def rebuild(self, paper_ids: list[str] | None = None) -> FTSIndexResult:
        init_db(self.settings)
        with session_scope(self.settings) as session:
            stmt = select(Chunk)
            if paper_ids:
                stmt = stmt.where(Chunk.paper_id.in_(paper_ids))
            chunks = list(session.scalars(stmt))

            if paper_ids:
                session.execute(
                    text(
                        "DELETE FROM chunks_fts WHERE paper_id IN ("
                        + ",".join([":p" + str(i) for i in range(len(paper_ids))])
                        + ")"
                    ),
                    {"p" + str(i): pid for i, pid in enumerate(paper_ids)},
                )
            else:
                session.execute(text("DELETE FROM chunks_fts"))

            for chunk in chunks:
                session.execute(
                    text(
                        """
                        INSERT INTO chunks_fts(chunk_id, paper_id, section_type, section_title, text)
                        VALUES (:chunk_id, :paper_id, :section_type, :section_title, :text)
                        """
                    ),
                    {
                        "chunk_id": chunk.chunk_id,
                        "paper_id": chunk.paper_id,
                        "section_type": chunk.section_type or "",
                        "section_title": chunk.section_title or "",
                        "text": chunk.text,
                    },
                )
        return FTSIndexResult(indexed_chunks=len(chunks), paper_ids=paper_ids or [])

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Simple local full-text search helper for development/tests."""

        init_db(self.settings)
        with session_scope(self.settings) as session:
            rows = session.execute(
                text(
                    """
                    SELECT chunk_id, paper_id, section_type, section_title, snippet(chunks_fts, 4, '[', ']', ' … ', 20) AS snippet
                    FROM chunks_fts
                    WHERE chunks_fts MATCH :query
                    LIMIT :limit
                    """
                ),
                {"query": query, "limit": limit},
            ).mappings().all()
            return [dict(row) for row in rows]
