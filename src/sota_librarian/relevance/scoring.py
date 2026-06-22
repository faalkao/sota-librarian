"""Topic-specific relevance and ranking for Stage 8."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import delete, select

from sota_librarian.config import Settings
from sota_librarian.db.models import (
    CanonicalPaper,
    LegalAccessStatus,
    TopicPaperLink,
    TopicRanking,
    TopicRelevanceScore,
    TopicReviewDecision,
    TopicWorkspace,
    UncertainRelevanceQueue,
    utc_now_iso,
)
from sota_librarian.db.session import session_scope
from sota_librarian.relevance.domain_classifier import (
    geography_score,
    low_emission_score,
    mrv_score,
    negative_penalty,
    rice_domain_score,
    scaling_score,
)
from sota_librarian.relevance.facet_coverage import facet_coverage_score
from sota_librarian.relevance.fulltext import compute_fulltext_relevance
from sota_librarian.relevance.low_emission_rice_profile import (
    ECONOMICS_TERMS,
    HIGH_QUALITY_SOURCE_HINTS,
    INTERVENTION_TERMS,
    LOW_EMISSION_TERMS,
    MRV_TERMS,
    RICE_TERMS,
    SCALING_TERMS,
)
from sota_librarian.relevance.title_abstract import term_coverage, weighted_title_abstract
from sota_librarian.topic.high_recall_planner import build_low_emission_rice_query_plan


@dataclass(frozen=True)
class TopicScore:
    title_relevance: float
    abstract_relevance: float
    facet_coverage: float
    rice_domain_match: float
    low_emission_ghg_match: float
    mrv_accounting_match: float
    scaling_adoption_match: float
    economics_match: float
    geography_match: float
    negative_term_penalty: float
    metadata_quality: float
    source_venue_credibility: float
    legal_access_signal: float
    fulltext_relevance: float
    human_feedback_adjustment: float
    final_relevance_score: float
    evidence_ids: list[str]
    explanation: str


def score_paper_for_topic(settings: Settings, topic: TopicWorkspace, paper: CanonicalPaper) -> TopicScore:
    title = paper.canonical_title or ""
    abstract = paper.abstract or ""
    plan = build_low_emission_rice_query_plan(topic.topic)
    all_facets = plan.core_facets + plan.intervention_facets + plan.mrv_ghg_facets + plan.scaling_facets + plan.geography_facets
    domain_terms = RICE_TERMS + LOW_EMISSION_TERMS + INTERVENTION_TERMS + MRV_TERMS + SCALING_TERMS
    title_rel = weighted_title_abstract(title, "", domain_terms)
    abstract_rel = weighted_title_abstract("", abstract, domain_terms)
    facet_cov = facet_coverage_score(f"{title} {abstract}", all_facets)
    rice = rice_domain_score(title, abstract)
    low = low_emission_score(title, abstract)
    mrv = mrv_score(title, abstract)
    scale = scaling_score(title, abstract)
    economics = max(term_coverage(title, ECONOMICS_TERMS), term_coverage(abstract, ECONOMICS_TERMS))
    geo = geography_score(title, abstract)
    penalty = negative_penalty(title, abstract)
    metadata = _metadata_quality(paper)
    source = _source_venue_credibility(paper)
    legal = _legal_access_signal(settings, paper.paper_id)
    fulltext = compute_fulltext_relevance(settings, paper.paper_id)
    human = _human_adjustment(settings, topic.topic_id, paper.paper_id)
    final = (
        0.14 * title_rel
        + 0.16 * abstract_rel
        + 0.12 * facet_cov
        + 0.14 * rice
        + 0.14 * low
        + 0.08 * mrv
        + 0.08 * scale
        + 0.04 * economics
        + 0.04 * geo
        + 0.04 * metadata
        + 0.03 * source
        + 0.02 * legal
        + 0.09 * fulltext.score
        + human
        - 0.20 * penalty
    )
    final = max(0.0, min(1.0, final))
    explanation = (
        f"rice={rice:.2f}; low_emission={low:.2f}; mrv={mrv:.2f}; "
        f"scaling={scale:.2f}; fulltext={fulltext.score:.2f}; penalty={penalty:.2f}; human={human:.2f}"
    )
    return TopicScore(title_rel, abstract_rel, facet_cov, rice, low, mrv, scale, economics, geo, penalty, metadata, source, legal, fulltext.score, human, final, fulltext.evidence_ids, explanation)


def rank_topic(settings: Settings, topic_id: str) -> dict:
    with session_scope(settings) as session:
        topic = session.scalar(select(TopicWorkspace).where(TopicWorkspace.topic_id == topic_id))
        if not topic:
            raise FileNotFoundError(f"Topic workspace not found: {topic_id}")
        links = session.scalars(select(TopicPaperLink).where(TopicPaperLink.topic_id == topic_id)).all()
        paper_ids = [l.paper_id for l in links]
        papers = list(session.scalars(select(CanonicalPaper).where(CanonicalPaper.paper_id.in_(paper_ids))).all()) if paper_ids else []
        topic_copy = TopicWorkspace(
            topic_id=topic.topic_id, topic=topic.topic, normalized_topic=topic.normalized_topic,
            profile=topic.profile, inclusion_criteria=topic.inclusion_criteria,
            exclusion_criteria=topic.exclusion_criteria, workspace_dir=topic.workspace_dir,
        )
    rows = []
    excluded = []
    relevance_rows = []
    queue_rows = []
    now = datetime.now(UTC).isoformat()
    with session_scope(settings) as session:
        session.execute(delete(TopicRelevanceScore).where(TopicRelevanceScore.topic_id == topic_id))
        session.execute(delete(TopicRanking).where(TopicRanking.topic_id == topic_id))
        session.execute(delete(UncertainRelevanceQueue).where(UncertainRelevanceQueue.topic_id == topic_id))
        for paper in papers:
            score = score_paper_for_topic(settings, topic_copy, paper)
            tier = _topic_tier(score.final_relevance_score, score)
            link = session.scalar(select(TopicPaperLink).where(TopicPaperLink.topic_id == topic_id, TopicPaperLink.paper_id == paper.paper_id))
            if link:
                link.topic_tier = tier
                link.status = "excluded_for_topic" if tier == "D" else "candidate"
                link.updated_at = utc_now_iso()
            relevance_id = f"trs_{uuid4().hex[:12]}"
            session.add(TopicRelevanceScore(
                relevance_id=relevance_id, topic_id=topic_id, paper_id=paper.paper_id, run_id=None,
                title_relevance=score.title_relevance, abstract_relevance=score.abstract_relevance,
                facet_coverage=score.facet_coverage, rice_domain_match=score.rice_domain_match,
                low_emission_ghg_match=score.low_emission_ghg_match, mrv_accounting_match=score.mrv_accounting_match,
                scaling_adoption_match=score.scaling_adoption_match, economics_match=score.economics_match,
                geography_match=score.geography_match, negative_term_penalty=score.negative_term_penalty,
                metadata_quality=score.metadata_quality, source_venue_credibility=score.source_venue_credibility,
                legal_access_signal=score.legal_access_signal, fulltext_relevance=score.fulltext_relevance,
                human_feedback_adjustment=score.human_feedback_adjustment, final_relevance_score=score.final_relevance_score,
                evidence_ids_json=json.dumps(score.evidence_ids), explanation=score.explanation,
            ))
            relevance_rows.append(_relevance_row(paper, score, tier))
            rank_score = _final_rank_score(score, paper)
            if tier == "D":
                excluded.append({"paper_id": paper.paper_id, "title": paper.canonical_title, "tier": tier, "reason": score.explanation})
                continue
            if 0.38 <= score.final_relevance_score <= 0.65:
                qid = f"urq_{uuid4().hex[:12]}"
                reason = "Uncertain topic relevance; human review recommended."
                session.add(UncertainRelevanceQueue(queue_id=qid, topic_id=topic_id, paper_id=paper.paper_id, uncertainty_type="uncertain_relevance", reason=reason, suggested_action="accept|reject|boost|demote", status="pending"))
                queue_rows.append({"queue_id": qid, "paper_id": paper.paper_id, "title": paper.canonical_title, "uncertainty_type": "uncertain_relevance", "reason": reason, "suggested_action": "accept|reject|boost|demote"})
            rows.append({"paper_id": paper.paper_id, "title": paper.canonical_title, "year": paper.year or "", "venue": paper.venue or "", "topic_tier": tier, "total_score": rank_score, "relevance_score": score.final_relevance_score, "explanation": score.explanation})
        rows.sort(key=lambda x: x["total_score"], reverse=True)
        for idx, row in enumerate(rows, 1):
            row["rank"] = idx
            session.add(TopicRanking(topic_ranking_id=f"trank_{uuid4().hex[:12]}", topic_id=topic_id, paper_id=row["paper_id"], rank=idx, total_score=row["total_score"], relevance_score=row["relevance_score"], global_quality_score=0.5, topic_role_importance=0.5, topic_tier=row["topic_tier"], explanation=row["explanation"], created_at=now))
    return {"ranked": rows, "excluded": excluded, "relevance": relevance_rows, "queue": queue_rows}


def _metadata_quality(paper: CanonicalPaper) -> float:
    bits = [bool(paper.canonical_title), bool(paper.abstract), bool(paper.year), bool(paper.venue)]
    return sum(bits) / len(bits)


def _source_venue_credibility(paper: CanonicalPaper) -> float:
    venue = (paper.venue or "").lower()
    if any(h in venue for h in HIGH_QUALITY_SOURCE_HINTS):
        return 0.9
    if venue:
        return 0.55
    return 0.35


def _legal_access_signal(settings: Settings, paper_id: str) -> float:
    with session_scope(settings) as session:
        access = session.scalar(select(LegalAccessStatus).where(LegalAccessStatus.paper_id == paper_id))
        if not access:
            return 0.0
        if access.decision == "downloaded" or access.best_pdf_url:
            return 1.0
        return 0.4


def _human_adjustment(settings: Settings, topic_id: str, paper_id: str) -> float:
    with session_scope(settings) as session:
        decisions = session.scalars(select(TopicReviewDecision).where(TopicReviewDecision.topic_id == topic_id, TopicReviewDecision.paper_id == paper_id)).all()
    adj = 0.0
    for d in decisions:
        if d.decision == "accept":
            adj += 0.10
        elif d.decision == "boost":
            adj += 0.15
        elif d.decision == "demote":
            adj -= 0.15
        elif d.decision == "reject":
            adj -= 1.0
    return max(-1.0, min(0.25, adj))


def _topic_tier(final: float, score: TopicScore) -> str:
    if final >= 0.72 or (score.rice_domain_match >= 0.5 and score.low_emission_ghg_match >= 0.5 and final >= 0.62):
        return "A"
    if final >= 0.52:
        return "B"
    if final >= 0.35:
        return "C"
    return "D"


def _final_rank_score(score: TopicScore, paper: CanonicalPaper) -> float:
    recency = 0.5
    if paper.year:
        recency = max(0.0, min(1.0, (paper.year - 2000) / 26))
    evidence_strength = max(score.fulltext_relevance, score.metadata_quality)
    return min(1.0, 0.55 * score.final_relevance_score + 0.12 * score.mrv_accounting_match + 0.12 * score.scaling_adoption_match + 0.08 * evidence_strength + 0.08 * recency + 0.05 * score.source_venue_credibility)


def _relevance_row(paper: CanonicalPaper, score: TopicScore, tier: str) -> dict:
    return {
        "paper_id": paper.paper_id, "title": paper.canonical_title, "topic_tier": tier,
        "title_relevance": score.title_relevance, "abstract_relevance": score.abstract_relevance,
        "facet_coverage": score.facet_coverage, "rice_domain_match": score.rice_domain_match,
        "low_emission_ghg_match": score.low_emission_ghg_match, "mrv_accounting_match": score.mrv_accounting_match,
        "scaling_adoption_match": score.scaling_adoption_match, "economics_match": score.economics_match,
        "geography_match": score.geography_match, "negative_term_penalty": score.negative_term_penalty,
        "fulltext_relevance": score.fulltext_relevance, "final_relevance_score": score.final_relevance_score,
        "explanation": score.explanation,
    }
