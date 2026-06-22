"""Transparent Stage 2 ranking engine."""

from __future__ import annotations

from dataclasses import dataclass

from sota_librarian.quality.tiering import QualityResult, topical_relevance
from sota_librarian.ranking.features import CanonicalCluster, citation_score, recency_score, text_contains_any
from sota_librarian.roles.classifier import RoleResult


@dataclass(slots=True)
class RankingResult:
    total_score: float
    features: dict[str, float]
    explanation: str


PROFILE_WEIGHTS = {
    "ai_fast_moving": {
        "topical_relevance": 0.18,
        "semantic_similarity": 0.12,
        "recency": 0.16,
        "citation_influence": 0.07,
        "citation_acceleration": 0.08,
        "venue_quality": 0.05,
        "methodological_importance": 0.14,
        "benchmark_relevance": 0.10,
        "dataset_relevance": 0.04,
        "review_value": 0.03,
        "critique_value": 0.02,
        "reproducibility": 0.04,
        "code_data": 0.04,
        "oa_availability": 0.02,
        "diversity": 0.02,
        "real_world_relevance": 0.05,
    },
    "interdisciplinary_applied": {
        "topical_relevance": 0.20,
        "semantic_similarity": 0.10,
        "recency": 0.08,
        "citation_influence": 0.10,
        "citation_acceleration": 0.04,
        "venue_quality": 0.08,
        "methodological_importance": 0.10,
        "benchmark_relevance": 0.07,
        "dataset_relevance": 0.06,
        "review_value": 0.07,
        "critique_value": 0.04,
        "reproducibility": 0.05,
        "code_data": 0.04,
        "oa_availability": 0.02,
        "diversity": 0.04,
        "real_world_relevance": 0.11,
    },
}


def _role_score(role: str, target: str) -> float:
    if role == target:
        return 1.0
    return 0.0


def score_paper(cluster: CanonicalCluster, role: RoleResult, quality: QualityResult, topic: str, profile: str) -> RankingResult:
    best = cluster.best
    text = best.text_for_rules.lower()
    citation = citation_score(cluster.max_citation_count)
    recent = recency_score(best.year)
    method_signal = 1.0 if role.role in {"SOTA", "method", "foundation"} else (0.65 if text_contains_any(text, ["model", "method", "framework", "algorithm", "pretraining"]) else 0.25)
    benchmark_signal = 1.0 if role.role == "benchmark" else (0.65 if text_contains_any(text, ["benchmark", "leaderboard", "geobench"]) else 0.15)
    dataset_signal = 1.0 if role.role == "dataset" else (0.55 if text_contains_any(text, ["dataset", "corpus"]) else 0.15)
    review_signal = 1.0 if role.role == "review/survey" else 0.10
    critique_signal = 1.0 if role.role in {"critique", "negative evidence", "replication"} else 0.10
    repro_signal = 0.75 if text_contains_any(text, ["reproducible", "replication", "open source"]) else 0.35
    code_data_signal = 0.70 if text_contains_any(text, ["github", "code", "dataset", "open source"]) else 0.30
    oa_signal = 1.0 if cluster.is_open_access or cluster.best_pdf_url else 0.20
    real_world = 0.80 if role.role in {"application", "implementation/deployment", "policy/social relevance"} or text_contains_any(text, ["application", "deployment", "operational", "case study", "field", "policy"]) else 0.35

    features = {
        "topical_relevance": topical_relevance(cluster, topic),
        "semantic_similarity": topical_relevance(cluster, topic),  # Stage 2 proxy; vector embeddings later.
        "recency": recent,
        "citation_influence": citation,
        "citation_acceleration": recent * citation,
        "venue_quality": quality.features.get("venue_or_source_credibility", 0.5),
        "methodological_importance": method_signal,
        "benchmark_relevance": benchmark_signal,
        "dataset_relevance": dataset_signal,
        "review_value": review_signal,
        "critique_value": critique_signal,
        "reproducibility": repro_signal,
        "code_data": code_data_signal,
        "oa_availability": oa_signal,
        "diversity": 0.50,  # Stage 2 neutral; explicit diversification arrives later.
        "real_world_relevance": real_world,
    }
    weights = PROFILE_WEIGHTS.get(profile, PROFILE_WEIGHTS["ai_fast_moving"])
    total = sum(features[k] * weights[k] for k in weights)
    if quality.tier == "D":
        total *= 0.15
    elif quality.tier == "C":
        total *= 0.70
    explanation = (
        f"role={role.role}; tier={quality.tier}; topical={features['topical_relevance']:.2f}; "
        f"recency={features['recency']:.2f}; citation={features['citation_influence']:.2f}; "
        f"method={features['methodological_importance']:.2f}; oa={features['oa_availability']:.2f}"
    )
    return RankingResult(total_score=round(total, 4), features=features, explanation=explanation)
