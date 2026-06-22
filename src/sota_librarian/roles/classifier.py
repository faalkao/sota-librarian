"""Deterministic paper-role classification for Stage 2."""

from __future__ import annotations

from dataclasses import dataclass

from sota_librarian.ranking.features import CanonicalCluster, text_contains_any


@dataclass(slots=True)
class RoleResult:
    role: str
    confidence: float
    evidence: str
    method: str = "deterministic_rules"


SURVEY_TERMS = ["survey", "review", "systematic review", "tutorial", "overview"]
BENCHMARK_TERMS = ["benchmark", "leaderboard", "evaluation benchmark", "geobench"]
DATASET_TERMS = ["dataset", "corpus", "data set", "benchmark dataset"]
METHOD_TERMS = [
    "method",
    "model",
    "architecture",
    "framework",
    "algorithm",
    "pretraining",
    "pre-training",
    "self-supervised",
    "foundation model",
    "transformer",
]
APPLICATION_TERMS = ["application", "case study", "mapping", "monitoring", "detection", "segmentation"]
CRITIQUE_TERMS = ["limitation", "limitations", "failure", "bias", "critique", "challenge", "pitfall"]
NEGATIVE_TERMS = ["negative result", "null result", "failed", "failure case", "does not improve"]
REPLICATION_TERMS = ["replication", "reproducibility", "reproduce", "reproducible"]
POLICY_TERMS = ["policy", "governance", "ethics", "social", "adoption", "stakeholder", "responsible"]
DEPLOYMENT_TERMS = ["deployment", "operational", "production", "real-world", "field deployment", "system"]
FOUNDATION_TERMS = ["foundational", "seminal", "foundation", "large-scale", "pretrained", "pre-trained"]


def classify_role(cluster: CanonicalCluster, topic: str | None = None) -> RoleResult:
    best = cluster.best
    text = " ".join([best.title or "", best.abstract or "", best.venue or ""]).lower()
    year = best.year
    citations = cluster.max_citation_count or 0
    topic_text = (topic or "").lower()

    is_recent = year is not None and year >= 2022
    strong_method_signal = text_contains_any(text, METHOD_TERMS)
    foundation_signal = text_contains_any(text, FOUNDATION_TERMS) or "foundation" in topic_text
    has_code_or_oa_signal = bool(best.pdf_url or best.best_oa_pdf_url or cluster.is_open_access)

    # Recent foundation/method papers should not be demoted to "benchmark" merely
    # because their abstract says they evaluate on benchmarks.
    if is_recent and strong_method_signal and foundation_signal:
        return RoleResult("SOTA", 0.82, "recent method/foundation-model signal")

    if text_contains_any(text, SURVEY_TERMS):
        return RoleResult("review/survey", 0.92, "title/abstract indicates survey or review")
    if text_contains_any(text, BENCHMARK_TERMS) and not strong_method_signal:
        return RoleResult("benchmark", 0.88, "title/abstract indicates benchmark or evaluation resource")
    if text_contains_any(text, DATASET_TERMS):
        return RoleResult("dataset", 0.86, "title/abstract indicates dataset or corpus")
    if text_contains_any(text, NEGATIVE_TERMS):
        return RoleResult("negative evidence", 0.82, "title/abstract indicates negative or null evidence")
    if text_contains_any(text, REPLICATION_TERMS):
        return RoleResult("replication", 0.80, "title/abstract indicates replication or reproducibility")
    if text_contains_any(text, CRITIQUE_TERMS):
        return RoleResult("critique", 0.78, "title/abstract indicates critique, limitations, or failure analysis")
    if text_contains_any(text, POLICY_TERMS):
        return RoleResult("policy/social relevance", 0.76, "title/abstract indicates policy, ethics, social, or adoption relevance")
    if text_contains_any(text, DEPLOYMENT_TERMS):
        return RoleResult("implementation/deployment", 0.76, "title/abstract indicates deployment or operational system")

    if citations >= 500 and (foundation_signal or strong_method_signal):
        return RoleResult("foundation", 0.82, "high citation influence and foundational/method signal")
    if strong_method_signal:
        return RoleResult("method", 0.74, "title/abstract indicates method, model, or framework")
    if text_contains_any(text, APPLICATION_TERMS):
        return RoleResult("application", 0.68, "title/abstract indicates application or task")
    if is_recent and has_code_or_oa_signal:
        return RoleResult("SOTA", 0.62, "recent open-access/code-adjacent candidate")

    return RoleResult("unclear", 0.35, "insufficient deterministic role evidence")
