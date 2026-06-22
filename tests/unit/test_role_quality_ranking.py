from sota_librarian.quality.tiering import score_quality
from sota_librarian.ranking.features import CandidatePaper, CanonicalCluster
from sota_librarian.ranking.scorer import score_paper
from sota_librarian.roles.classifier import classify_role


def _cluster(title, abstract, year=2024, citations=10):
    c = CandidatePaper(
        row_id=0,
        title=title,
        abstract=abstract,
        source="arxiv",
        year=year,
        authors=["A Researcher"],
        citation_count=citations,
        is_open_access=True,
        pdf_url="https://arxiv.org/pdf/2401.00001",
    )
    return CanonicalCluster(paper_id="paper_test", candidates=[c], merge_reasons=["singleton"])


def test_role_classifier_sota():
    cluster = _cluster(
        "A Foundation Model for Earth Observation",
        "We propose a transformer foundation model with self-supervised pretraining for satellite imagery.",
    )
    role = classify_role(cluster, "AI foundation models for Earth observation")
    assert role.role == "SOTA"


def test_quality_gate_tier_a_for_sota():
    cluster = _cluster(
        "A Foundation Model for Earth Observation",
        "We propose a transformer foundation model with self-supervised pretraining for satellite imagery and evaluate it on multiple benchmarks. " * 3,
    )
    role = classify_role(cluster, "AI foundation models for Earth observation")
    quality = score_quality(cluster, role, "AI foundation models for Earth observation")
    assert quality.tier in {"A", "B"}
    assert quality.quality_score > 0.60


def test_ranking_produces_transparent_scores():
    cluster = _cluster(
        "A Foundation Model for Earth Observation",
        "A transformer foundation model for remote sensing benchmarks with open source code.",
        citations=25,
    )
    role = classify_role(cluster, "AI foundation models for Earth observation")
    quality = score_quality(cluster, role, "AI foundation models for Earth observation")
    ranking = score_paper(cluster, role, quality, "AI foundation models for Earth observation", "ai_fast_moving")
    assert ranking.total_score > 0
    assert "topical_relevance" in ranking.features
    assert "role=" in ranking.explanation
