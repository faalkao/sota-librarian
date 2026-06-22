"""Stage 2 Tier A/B/C/D quality gate."""

from __future__ import annotations

from dataclasses import dataclass

from sota_librarian.ranking.features import (
    CanonicalCluster,
    citation_score,
    recency_score,
    text_contains_any,
)
from sota_librarian.roles.classifier import RoleResult


@dataclass(slots=True)
class QualityResult:
    tier: str
    quality_score: float
    reason: str
    hard_flags: list[str]
    features: dict[str, float]


SUSPICIOUS_TERMS = ["predatory", "fake", "spam"]
METHOD_TERMS = ["method", "model", "framework", "algorithm", "transformer", "pretraining", "foundation model"]
BENCHMARK_TERMS = ["benchmark", "dataset", "leaderboard", "corpus"]
REAL_WORLD_TERMS = ["application", "deployment", "operational", "case study", "field", "policy", "practice"]


def topical_relevance(cluster: CanonicalCluster, topic: str) -> float:
    best = cluster.best
    text = f"{best.title} {best.abstract or ''}".lower()
    topic_terms = [t for t in topic.lower().replace("/", " ").replace("-", " ").split() if len(t) > 2]
    if not topic_terms:
        return 0.5
    matches = sum(1 for term in set(topic_terms) if term in text)
    return min(1.0, matches / max(3, min(len(set(topic_terms)), 12)) + (0.15 if matches else 0.0))


def abstract_quality(cluster: CanonicalCluster) -> float:
    abstract = cluster.best.abstract or ""
    if not abstract:
        return 0.15
    words = abstract.split()
    if len(words) >= 120:
        return 0.90
    if len(words) >= 60:
        return 0.75
    if len(words) >= 25:
        return 0.55
    return 0.30


def venue_credibility(cluster: CanonicalCluster) -> float:
    venue = (cluster.best.venue or "").lower()
    sources = set(cluster.sources)
    if "arxiv" in sources or "semantic_scholar" in sources or "openalex" in sources:
        base = 0.65
    else:
        base = 0.50
    strong_terms = ["nature", "science", "ieee", "acm", "neurips", "icml", "iclr", "cvpr", "remote sensing", "isprs"]
    if any(t in venue for t in strong_terms):
        base += 0.20
    if any(t in venue for t in SUSPICIOUS_TERMS):
        base -= 0.40
    return max(0.0, min(1.0, base))


def metadata_completeness(cluster: CanonicalCluster) -> float:
    best = cluster.best
    fields = [best.title, best.abstract, best.authors, best.year, best.venue, cluster.identifiers]
    return sum(1 for f in fields if f) / len(fields)


def role_importance(role: RoleResult) -> float:
    return {
        "SOTA": 0.95,
        "foundation": 0.90,
        "review/survey": 0.82,
        "benchmark": 0.86,
        "dataset": 0.84,
        "method": 0.78,
        "critique": 0.72,
        "negative evidence": 0.72,
        "replication": 0.70,
        "implementation/deployment": 0.70,
        "application": 0.62,
        "policy/social relevance": 0.62,
        "unclear": 0.25,
    }.get(role.role, 0.30)


def score_quality(cluster: CanonicalCluster, role: RoleResult, topic: str) -> QualityResult:
    best = cluster.best
    text = best.text_for_rules.lower()
    hard_flags: list[str] = []

    if not best.title or best.title.lower().startswith("untitled"):
        hard_flags.append("missing_title")
    if text_contains_any(text, SUSPICIOUS_TERMS) and role.role == "unclear":
        hard_flags.append("suspicious_low_value")
    if topical_relevance(cluster, topic) < 0.10 and role.role == "unclear":
        hard_flags.append("very_low_topic_relevance")

    features = {
        "topical_relevance": topical_relevance(cluster, topic),
        "semantic_similarity": topical_relevance(cluster, topic),  # Stage 2 proxy; embeddings arrive later.
        "abstract_quality": abstract_quality(cluster),
        "venue_or_source_credibility": venue_credibility(cluster),
        "recency": recency_score(best.year),
        "recency_adjusted_citation_influence": citation_score(cluster.max_citation_count),
        "methodological_or_role_importance": role_importance(role),
        "benchmark_dataset_importance": 1.0 if role.role in {"benchmark", "dataset"} else (0.45 if text_contains_any(text, BENCHMARK_TERMS) else 0.20),
        "code_data_reproducibility": 0.65 if text_contains_any(text, ["code", "github", "reproducible", "open source"]) else 0.35,
        "real_world_relevance": 0.75 if text_contains_any(text, REAL_WORLD_TERMS) else 0.35,
        "metadata_completeness": metadata_completeness(cluster),
        "non_suspiciousness": 0.0 if "suspicious_low_value" in hard_flags else 1.0,
    }
    weights = {
        "topical_relevance": 0.18,
        "semantic_similarity": 0.12,
        "abstract_quality": 0.10,
        "venue_or_source_credibility": 0.10,
        "recency": 0.08,
        "recency_adjusted_citation_influence": 0.08,
        "methodological_or_role_importance": 0.07,
        "benchmark_dataset_importance": 0.07,
        "code_data_reproducibility": 0.06,
        "real_world_relevance": 0.06,
        "metadata_completeness": 0.04,
        "non_suspiciousness": 0.04,
    }
    score = sum(features[k] * weights[k] for k in weights)

    if hard_flags:
        tier = "D"
        reason = f"Hard exclusion flags: {', '.join(hard_flags)}"
    elif score >= 0.78 or (role.role in {"SOTA", "foundation", "benchmark", "dataset", "review/survey"} and score >= 0.65):
        tier = "A"
        reason = f"Tier A: {role.role} paper with quality score {score:.2f}"
    elif score >= 0.60:
        tier = "B"
        reason = f"Tier B: useful relevant paper with quality score {score:.2f}"
    elif score >= 0.42:
        tier = "C"
        reason = f"Tier C: marginal metadata-only candidate with quality score {score:.2f}"
    else:
        tier = "D"
        reason = f"Tier D: weak/off-topic candidate with quality score {score:.2f}"

    return QualityResult(tier=tier, quality_score=round(score, 4), reason=reason, hard_flags=hard_flags, features=features)
