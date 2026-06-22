"""Heuristic extractors for Stage 6 strategy reports.

These functions are intentionally deterministic. They turn ranked metadata and
local evidence chunks into structured research-strategy outputs without making
unsupported claims beyond the local corpus.
"""

from __future__ import annotations

import re

from sota_librarian.strategy.models import EvidenceSnippet, RankedPaperLite

METHOD_TERMS = {
    "transformer",
    "foundation model",
    "self-supervised",
    "contrastive",
    "masked autoencoder",
    "pretrain",
    "pretraining",
    "vision transformer",
    "multimodal",
    "retrieval",
    "segmentation",
    "classification",
}

DATASET_TERMS = {
    "dataset",
    "benchmark",
    "bigearthnet",
    "sen12ms",
    "sentinel",
    "landsat",
    "spacenet",
    "xview",
    "geobench",
    "satlas",
}

LIMITATION_TERMS = {
    "limitation",
    "limitations",
    "challenge",
    "challenges",
    "future work",
    "uncertainty",
    "bias",
    "domain shift",
    "lack",
    "scarce",
    "small sample",
    "generalization",
    "generalisation",
}

DEPLOYMENT_TERMS = {
    "deploy",
    "deployment",
    "operational",
    "application",
    "real-world",
    "production",
    "monitoring",
    "decision support",
    "implementation",
}


def select_sota_shortlist(papers: list[RankedPaperLite], limit: int = 12) -> list[RankedPaperLite]:
    allowed = [p for p in papers if p.quality_tier in {"A", "B"}]
    sota = [p for p in allowed if p.role in {"sota", "method", "benchmark", "dataset", "foundation"}]
    if len(sota) < min(limit, 5):
        sota = allowed
    return sorted(sota, key=lambda p: (p.rank is None, p.rank or 999999, -p.total_score))[:limit]


def select_newest_important(papers: list[RankedPaperLite], limit: int = 10) -> list[RankedPaperLite]:
    candidates = [p for p in papers if p.quality_tier in {"A", "B"} and p.year]
    return sorted(candidates, key=lambda p: (-(p.year or 0), p.rank or 999999))[:limit]


def select_foundational(papers: list[RankedPaperLite], limit: int = 10) -> list[RankedPaperLite]:
    candidates = [p for p in papers if p.role in {"foundation", "review_survey"} or p.total_score >= 0.70]
    return sorted(candidates, key=lambda p: (-p.total_score, p.rank or 999999))[:limit]


def select_role(papers: list[RankedPaperLite], roles: set[str], limit: int = 20) -> list[RankedPaperLite]:
    return [p for p in papers if p.role in roles and p.quality_tier in {"A", "B", "C"}][:limit]


def extract_method_rows(papers: list[RankedPaperLite], snippets: list[EvidenceSnippet]) -> list[dict]:
    rows = []
    by_paper = _snippets_by_paper(snippets)
    for paper in papers:
        if paper.quality_tier == "D":
            continue
        text = " ".join(s.text for s in by_paper.get(paper.paper_id, []))
        combined = f"{paper.title} {text}".lower()
        if paper.role not in {"method", "sota", "foundation", "application", "implementation_deployment"} and not any(t in combined for t in METHOD_TERMS):
            continue
        methods = _matched_terms(combined, METHOD_TERMS)
        evidence = by_paper.get(paper.paper_id, [])[:2]
        rows.append(
            {
                "paper_id": paper.paper_id,
                "title": paper.title,
                "year": paper.year or "",
                "role": paper.role,
                "quality_tier": paper.quality_tier,
                "total_score": f"{paper.total_score:.4f}",
                "detected_method_terms": "; ".join(methods) if methods else "not explicit in local evidence",
                "evidence_ids": "; ".join(s.evidence_id for s in evidence),
                "evidence_summary": " | ".join(s.text[:220] for s in evidence),
            }
        )
    return rows


def extract_dataset_rows(papers: list[RankedPaperLite], snippets: list[EvidenceSnippet]) -> list[dict]:
    rows = []
    by_paper = _snippets_by_paper(snippets)
    for paper in papers:
        text = " ".join(s.text for s in by_paper.get(paper.paper_id, []))
        combined = f"{paper.title} {text}".lower()
        terms = _matched_terms(combined, DATASET_TERMS)
        if paper.role not in {"dataset", "benchmark"} and not terms:
            continue
        evidence = by_paper.get(paper.paper_id, [])[:2]
        rows.append(
            {
                "paper_id": paper.paper_id,
                "title": paper.title,
                "year": paper.year or "",
                "role": paper.role,
                "detected_dataset_benchmark_terms": "; ".join(terms) if terms else "not explicit in local evidence",
                "evidence_ids": "; ".join(s.evidence_id for s in evidence),
                "evidence_summary": " | ".join(s.text[:220] for s in evidence),
            }
        )
    return rows


def extract_gap_items(snippets: list[EvidenceSnippet], limit: int = 12) -> list[dict]:
    items = []
    for snippet in snippets:
        text_l = snippet.text.lower()
        terms = _matched_terms(text_l, LIMITATION_TERMS)
        if terms:
            items.append(
                {
                    "gap_or_limitation": _best_sentence(snippet.text),
                    "evidence_id": snippet.evidence_id,
                    "paper_id": snippet.paper_id,
                    "source": snippet.citation,
                    "matched_terms": "; ".join(terms),
                }
            )
    return items[:limit]


def extract_implementation_items(papers: list[RankedPaperLite], snippets: list[EvidenceSnippet], limit: int = 12) -> list[dict]:
    items = []
    by_paper = _snippets_by_paper(snippets)
    for paper in papers:
        text = " ".join(s.text for s in by_paper.get(paper.paper_id, []))
        combined = f"{paper.title} {text}".lower()
        terms = _matched_terms(combined, DEPLOYMENT_TERMS)
        if not terms and paper.real_world_relevance < 0.20:
            continue
        evidence = by_paper.get(paper.paper_id, [])[:1]
        rationale = "Local evidence indicates application/deployment relevance." if terms else "Ranking features indicate real-world relevance; verify with full paper reading."
        items.append(
            {
                "opportunity": f"Assess deployability of: {paper.title}",
                "paper_id": paper.paper_id,
                "role": paper.role,
                "quality_tier": paper.quality_tier,
                "evidence_ids": "; ".join(s.evidence_id for s in evidence),
                "rationale": rationale,
                "detected_terms": "; ".join(terms),
            }
        )
    return items[:limit]


def _snippets_by_paper(snippets: list[EvidenceSnippet]) -> dict[str, list[EvidenceSnippet]]:
    result: dict[str, list[EvidenceSnippet]] = {}
    for snippet in snippets:
        result.setdefault(snippet.paper_id, []).append(snippet)
    return result


def _matched_terms(text: str, terms: set[str]) -> list[str]:
    matches = []
    for term in sorted(terms):
        if term in text:
            matches.append(term)
    return matches


def _best_sentence(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if len(s.strip()) > 30]
    if not sentences:
        return cleaned[:360]
    return max(sentences[:5], key=len)[:420]
