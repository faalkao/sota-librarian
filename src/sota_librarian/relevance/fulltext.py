"""Full-text-aware relevance scoring over parsed chunks."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select

from sota_librarian.config import Settings
from sota_librarian.db.models import Chunk
from sota_librarian.db.session import session_scope
from sota_librarian.relevance.low_emission_rice_profile import (
    ECONOMICS_TERMS,
    INTERVENTION_TERMS,
    LOW_EMISSION_TERMS,
    MRV_TERMS,
    RICE_TERMS,
    SCALING_TERMS,
)
from sota_librarian.relevance.title_abstract import term_coverage


@dataclass(frozen=True)
class FullTextRelevance:
    score: float
    evidence_ids: list[str] = field(default_factory=list)


def compute_fulltext_relevance(settings: Settings, paper_id: str, max_chunks: int = 50) -> FullTextRelevance:
    with session_scope(settings) as session:
        chunks = session.scalars(select(Chunk).where(Chunk.paper_id == paper_id).limit(max_chunks)).all()
        texts = [(c.evidence_id, c.text, c.section_type or "body") for c in chunks]
    if not texts:
        return FullTextRelevance(0.0, [])
    best: list[tuple[float, str]] = []
    for evidence_id, text, section_type in texts:
        score = (
            0.20 * term_coverage(text, RICE_TERMS)
            + 0.20 * term_coverage(text, LOW_EMISSION_TERMS)
            + 0.18 * term_coverage(text, INTERVENTION_TERMS)
            + 0.16 * term_coverage(text, MRV_TERMS)
            + 0.14 * term_coverage(text, SCALING_TERMS)
            + 0.08 * term_coverage(text, ECONOMICS_TERMS)
        )
        if section_type in {"methods", "results", "discussion", "abstract"}:
            score *= 1.08
        best.append((score, evidence_id))
    best.sort(reverse=True)
    top_scores = [s for s, _ in best[:5]]
    final = min(1.0, sum(top_scores) / max(1, len(top_scores)))
    evidence_ids = [eid for s, eid in best[:5] if s > 0]
    return FullTextRelevance(final, evidence_ids)
