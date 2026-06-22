"""Placeholder indexing interfaces for Stage 4/5."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IndexingResult:
    indexed_chunks: int
    index_name: str


class IndexManager:
    """Stage 4 will implement SQLite FTS5 and later vector indexing."""

    def index_run(self, run_id: str) -> IndexingResult:
        raise NotImplementedError("Indexing is implemented in Stage 4.")
