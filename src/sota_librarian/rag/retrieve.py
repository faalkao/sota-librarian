"""Local retrieval over parsed chunks and SQLite FTS5."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select, text

from sota_librarian.config import Settings
from sota_librarian.db.models import CanonicalPaper, Chunk, RankingScore, SearchRun
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.rag.question_classifier import QuestionClassification


@dataclass(slots=True)
class RetrievedEvidence:
    evidence_id: str
    chunk_id: str
    paper_id: str
    title: str
    year: int | None
    section_type: str | None
    section_title: str | None
    page_start: int | None
    page_end: int | None
    text: str
    snippet: str
    score: float
    retrieval_method: str


STOPWORDS = {
    "the", "and", "for", "with", "from", "this", "that", "what", "which", "are", "is", "was",
    "were", "how", "does", "do", "main", "key", "paper", "papers", "about", "into", "over",
    "under", "between", "using", "used", "their", "they", "them", "these", "those", "can", "could",
}


def tokenize_query(question: str) -> list[str]:
    terms = [t.lower() for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9_\-]{2,}", question)]
    cleaned = []
    for term in terms:
        if term in STOPWORDS:
            continue
        if term not in cleaned:
            cleaned.append(term)
    return cleaned[:12]


def make_fts_query(question: str) -> str:
    terms = tokenize_query(question)
    if not terms:
        return '"' + question.replace('"', ' ')[:80] + '"'
    # Prefix queries improve recall for phrases like benchmark/benchmarks while
    # keeping the query safe for SQLite FTS5.
    return " OR ".join(f'"{term}"' for term in terms)


class LocalRetriever:
    """Hybrid-lite retriever for Stage 5.

    MVP behaviour:
    - primary: SQLite FTS5 over parsed chunks;
    - fallback: LIKE scan over chunks when FTS has no hit;
    - reranking-lite: section preference, ranking score and lexical overlap.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def retrieve(
        self,
        run: SearchRun,
        question: str,
        classification: QuestionClassification,
        top_k: int = 8,
    ) -> list[RetrievedEvidence]:
        init_db(self.settings)
        paper_ids = self._paper_ids_for_run(run.run_id)
        rows = self._fts_search(question, paper_ids, run.run_id, limit=max(top_k * 4, 20))
        if not rows:
            rows = self._like_search(question, paper_ids, limit=max(top_k * 4, 20))
        scored = [self._to_evidence(row, question, classification) for row in rows]
        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:top_k]

    def _paper_ids_for_run(self, run_id: str) -> list[str]:
        run_dir = self.settings.app.run_dir / run_id
        for filename in ["ranked_papers.csv", "canonical_papers.csv", "critical_missing_papers.csv"]:
            path = run_dir / filename
            if path.exists():
                import csv

                with path.open("r", encoding="utf-8", newline="") as f:
                    return sorted({row["paper_id"] for row in csv.DictReader(f) if row.get("paper_id")})
        return []

    def _fts_search(self, question: str, paper_ids: list[str], run_id: str, limit: int) -> list[dict]:
        fts_query = make_fts_query(question)
        params: dict[str, object] = {"query": fts_query, "limit": limit}
        paper_filter = ""
        if paper_ids:
            placeholders = ",".join(f":p{i}" for i in range(len(paper_ids)))
            paper_filter = f"AND f.paper_id IN ({placeholders})"
            params.update({f"p{i}": pid for i, pid in enumerate(paper_ids)})

        sql = f"""
            SELECT
                f.chunk_id,
                f.paper_id,
                f.section_type,
                f.section_title,
                snippet(chunks_fts, 4, '[', ']', ' … ', 28) AS snippet,
                c.evidence_id,
                c.page_start,
                c.page_end,
                c.text AS chunk_text,
                p.canonical_title AS title,
                p.year AS year,
                COALESCE(r.total_score, 0.0) AS paper_rank_score,
                bm25(chunks_fts) AS bm25_score
            FROM chunks_fts f
            JOIN chunks c ON c.chunk_id = f.chunk_id
            LEFT JOIN canonical_papers p ON p.paper_id = f.paper_id
            LEFT JOIN ranking_scores r ON r.paper_id = f.paper_id AND r.run_id = :run_id
            WHERE chunks_fts MATCH :query {paper_filter}
            ORDER BY bm25(chunks_fts)
            LIMIT :limit
        """
        params["run_id"] = run_id
        try:
            with session_scope(self.settings) as session:
                return [dict(row) for row in session.execute(text(sql), params).mappings().all()]
        except Exception:
            # FTS5 can reject unusual MATCH syntax; fallback caller will handle.
            return []


    def _like_search(self, question: str, paper_ids: list[str], limit: int) -> list[dict]:
        terms = tokenize_query(question)[:5]
        if not terms:
            terms = [question[:40].lower()]
        params: dict[str, object] = {"limit": limit}
        conditions = []
        for i, term in enumerate(terms):
            conditions.append(f"lower(c.text) LIKE :term{i}")
            params[f"term{i}"] = f"%{term.lower()}%"
        where = " OR ".join(conditions)
        paper_filter = ""
        if paper_ids:
            placeholders = ",".join(f":p{i}" for i in range(len(paper_ids)))
            paper_filter = f"AND c.paper_id IN ({placeholders})"
            params.update({f"p{i}": pid for i, pid in enumerate(paper_ids)})
        sql = f"""
            SELECT
                c.chunk_id,
                c.paper_id,
                c.section_type,
                c.section_title,
                substr(c.text, 1, 320) AS snippet,
                c.evidence_id,
                c.page_start,
                c.page_end,
                c.text AS chunk_text,
                p.canonical_title AS title,
                p.year AS year,
                0.0 AS paper_rank_score,
                0.0 AS bm25_score
            FROM chunks c
            LEFT JOIN canonical_papers p ON p.paper_id = c.paper_id
            WHERE ({where}) {paper_filter}
            LIMIT :limit
        """
        with session_scope(self.settings) as session:
            return [dict(row) for row in session.execute(text(sql), params).mappings().all()]

    def _to_evidence(
        self,
        row: dict,
        question: str,
        classification: QuestionClassification,
    ) -> RetrievedEvidence:
        text_value = row.get("chunk_text") or ""
        terms = tokenize_query(question)
        lexical_overlap = sum(1 for term in terms if term in text_value.lower()) / max(len(terms), 1)
        section_boost = 0.12 if (row.get("section_type") or "") in classification.section_preferences else 0.0
        paper_boost = min(float(row.get("paper_rank_score") or 0.0), 1.0) * 0.08
        length_penalty = 0.02 if len(text_value) < 80 else 0.0
        score = lexical_overlap + section_boost + paper_boost - length_penalty
        if row.get("bm25_score") is not None:
            # bm25 is lower-is-better in SQLite; convert only as a weak tie-breaker.
            try:
                score += 0.02 / (1.0 + abs(float(row.get("bm25_score") or 0.0)))
            except (ValueError, TypeError):
                pass
        snippet = clean_snippet(str(row.get("snippet") or text_value[:320]))
        return RetrievedEvidence(
            evidence_id=str(row.get("evidence_id") or row.get("chunk_id")),
            chunk_id=str(row.get("chunk_id")),
            paper_id=str(row.get("paper_id")),
            title=str(row.get("title") or "Untitled paper"),
            year=row.get("year"),
            section_type=row.get("section_type"),
            section_title=row.get("section_title"),
            page_start=row.get("page_start"),
            page_end=row.get("page_end"),
            text=text_value,
            snippet=snippet,
            score=score,
            retrieval_method="fts_or_like",
        )


def clean_snippet(snippet: str) -> str:
    snippet = re.sub(r"\s+", " ", snippet).strip()
    return snippet[:700]
