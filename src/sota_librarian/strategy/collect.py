"""Collect ranked-paper and local-evidence inputs for Stage 6 reports."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from sqlalchemy import desc, select

from sota_librarian.config import Settings
from sota_librarian.db.models import CanonicalPaper, Chunk, PDFRecord, SearchRun
from sota_librarian.db.session import session_scope
from sota_librarian.strategy.models import EvidenceSnippet, RankedPaperLite, StrategyBundle


def resolve_run(settings: Settings, run_id: str | None) -> SearchRun:
    with session_scope(settings) as session:
        if run_id and run_id != "latest":
            run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
        else:
            run = session.scalar(
                select(SearchRun)
                .where(
                    SearchRun.status.in_(
                        [
                            "parsed_indexed_stage4",
                            "acquired_stage3",
                            "ranked_stage2",
                            "strategy_reported_stage6",
                        ]
                    )
                )
                .order_by(desc(SearchRun.created_at))
            )
        if not run:
            raise FileNotFoundError("No ranked/acquired/parsed run found. Run 'sota rank' first.")
        return SearchRun(
            run_id=run.run_id,
            topic=run.topic,
            profile=run.profile,
            config_hash=run.config_hash,
            created_at=run.created_at,
            completed_at=run.completed_at,
            status=run.status,
            source_set=run.source_set,
            notes=run.notes,
        )


def load_strategy_bundle(settings: Settings, run: SearchRun) -> StrategyBundle:
    run_dir = settings.app.run_dir / run.run_id
    papers = load_ranked_papers(run_dir)
    evidence = load_evidence_snippets(settings, [paper.paper_id for paper in papers])
    access_queue_count = _count_csv_rows(run_dir / "critical_missing_papers.csv")
    downloaded_pdf_count = _count_csv_rows(run_dir / "legal_download_manifest.json")
    # legal_download_manifest is JSON, not CSV; fallback to DB count below if not a CSV.
    if downloaded_pdf_count == 0:
        with session_scope(settings) as session:
            downloaded_pdf_count = session.scalar(select(PDFRecord).count()) if False else 0
            # SQLAlchemy count() is intentionally avoided for compatibility; count manually.
            downloaded_pdf_count = len(list(session.scalars(select(PDFRecord))))
    return StrategyBundle(
        run_id=run.run_id,
        topic=run.topic,
        ranked_papers=papers,
        evidence_snippets=evidence,
        access_queue_count=access_queue_count,
        downloaded_pdf_count=downloaded_pdf_count,
    )


def load_ranked_papers(run_dir: Path) -> list[RankedPaperLite]:
    path = run_dir / "ranked_papers.csv"
    if not path.exists():
        raise FileNotFoundError(f"Stage 2 output not found: {path}. Run 'sota rank' first.")
    rows: list[RankedPaperLite] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            rows.append(
                RankedPaperLite(
                    rank=_int_or_none(row.get("rank")),
                    paper_id=row.get("paper_id") or "",
                    title=row.get("title") or row.get("canonical_title") or "Untitled paper",
                    authors=row.get("authors") or None,
                    year=_int_or_none(row.get("year")),
                    venue=row.get("venue") or None,
                    doi=row.get("doi") or None,
                    role=row.get("role") or "unclear",
                    quality_tier=row.get("quality_tier") or "C",
                    total_score=_float(row.get("total_score")),
                    topical_relevance=_float(row.get("topical_relevance")),
                    methodological_importance=_float(row.get("methodological_importance")),
                    benchmark_relevance=_float(row.get("benchmark_relevance")),
                    dataset_relevance=_float(row.get("dataset_relevance")),
                    review_value=_float(row.get("review_value")),
                    critique_value=_float(row.get("critique_value")),
                    real_world_relevance=_float(row.get("real_world_relevance")),
                    score_explanation=row.get("score_explanation") or None,
                )
            )
    rows.sort(key=lambda p: (p.rank is None, p.rank or 999999, -p.total_score))
    return rows


def load_evidence_snippets(settings: Settings, paper_ids: list[str], limit_per_paper: int = 4) -> list[EvidenceSnippet]:
    if not paper_ids:
        return []
    snippets: list[EvidenceSnippet] = []
    with session_scope(settings) as session:
        for paper_id in paper_ids:
            paper = session.scalar(select(CanonicalPaper).where(CanonicalPaper.paper_id == paper_id))
            chunks = list(
                session.scalars(
                    select(Chunk)
                    .where(Chunk.paper_id == paper_id)
                    .order_by(Chunk.page_start.asc().nullslast(), Chunk.chunk_id.asc())
                    .limit(limit_per_paper)
                )
            )
            for chunk in chunks:
                snippets.append(
                    EvidenceSnippet(
                        evidence_id=chunk.evidence_id,
                        paper_id=chunk.paper_id,
                        title=paper.canonical_title if paper else chunk.paper_id,
                        section_type=chunk.section_type,
                        page_start=chunk.page_start,
                        page_end=chunk.page_end,
                        text=_clean_text(chunk.text, 700),
                        score=0.0,
                    )
                )
    return snippets


def _count_csv_rows(path: Path) -> int:
    if not path.exists() or path.suffix.lower() != ".csv":
        return 0
    with path.open("r", encoding="utf-8", newline="") as f:
        return sum(1 for _ in csv.DictReader(f))


def _clean_text(text: str, max_len: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:max_len]


def _float(value: str | None) -> float:
    try:
        return float(value or 0.0)
    except ValueError:
        return 0.0


def _int_or_none(value: str | int | None) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
