"""Placeholder ranking interfaces for Stage 2."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RankingResult:
    paper_id: str
    total_score: float
    component_scores: dict[str, float] = field(default_factory=dict)
    explanation: str = ""


class RankingEngine:
    """Stage 2 will implement transparent ranking profiles here."""

    def rank(self, paper_ids: list[str], profile: str = "ai_fast_moving") -> list[RankingResult]:
        raise NotImplementedError("Ranking is implemented in Stage 2.")
