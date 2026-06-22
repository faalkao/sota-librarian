"""Lightweight data models for Stage 6 strategy reporting."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class RankedPaperLite:
    """A compact representation of a ranked paper row.

    Stage 6 intentionally consumes stable CSV exports and SQLite evidence
    records, so these reports remain reproducible and do not depend on an LLM.
    """

    rank: int | None
    paper_id: str
    title: str
    authors: str | None = None
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    role: str = "unclear"
    quality_tier: str = "C"
    total_score: float = 0.0
    topical_relevance: float = 0.0
    methodological_importance: float = 0.0
    benchmark_relevance: float = 0.0
    dataset_relevance: float = 0.0
    review_value: float = 0.0
    critique_value: float = 0.0
    real_world_relevance: float = 0.0
    score_explanation: str | None = None

    @property
    def citation_label(self) -> str:
        year = f", {self.year}" if self.year else ""
        return f"{self.title}{year} ({self.paper_id})"


@dataclass(slots=True)
class EvidenceSnippet:
    evidence_id: str
    paper_id: str
    title: str
    section_type: str | None
    page_start: int | None
    page_end: int | None
    text: str
    score: float = 0.0

    @property
    def citation(self) -> str:
        pages = ""
        if self.page_start and self.page_end and self.page_start != self.page_end:
            pages = f", pp. {self.page_start}-{self.page_end}"
        elif self.page_start:
            pages = f", p. {self.page_start}"
        section = f", {self.section_type}" if self.section_type else ""
        return f"{self.title} [{self.evidence_id}{pages}{section}]"


@dataclass(slots=True)
class StrategyBundle:
    run_id: str
    topic: str
    ranked_papers: list[RankedPaperLite] = field(default_factory=list)
    evidence_snippets: list[EvidenceSnippet] = field(default_factory=list)
    access_queue_count: int = 0
    downloaded_pdf_count: int = 0
