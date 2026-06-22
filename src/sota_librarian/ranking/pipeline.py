"""Stage 2 ranking pipeline.

Consumes Stage 1 ``candidate_papers.csv`` and produces canonical papers,
identifier persistence, role/tier/ranking persistence, and auditable CSV/JSON
outputs. It intentionally does not download PDFs or perform RAG.
"""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete, desc, select

from sota_librarian.config import Settings
from sota_librarian.db.models import (
    CanonicalPaper,
    Identifier,
    PaperRole,
    QualityTier,
    RankingScore,
    SearchRun,
)
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.dedupe.matcher import (
    cluster_to_export_row,
    deduplicate_candidates,
    load_candidates,
    new_id,
)
from sota_librarian.quality.tiering import score_quality
from sota_librarian.ranking.features import normalise_title
from sota_librarian.ranking.scorer import score_paper
from sota_librarian.roles.classifier import classify_role


CANONICAL_COLUMNS = [
    "paper_id",
    "canonical_title",
    "normalized_title",
    "authors",
    "year",
    "publication_date",
    "venue",
    "abstract",
    "doi",
    "arxiv_id",
    "semantic_scholar_id",
    "openalex_id",
    "crossref_id",
    "pmid",
    "pmcid",
    "sources",
    "citation_count",
    "is_open_access",
    "oa_status",
    "license",
    "best_pdf_url",
    "candidate_rows",
    "merge_reasons",
]

QUALITY_COLUMNS = [
    "paper_id",
    "tier",
    "quality_score",
    "reason",
    "hard_flags",
]

RANKED_COLUMNS = [
    "rank",
    "paper_id",
    "title",
    "authors",
    "year",
    "venue",
    "doi",
    "arxiv_id",
    "semantic_scholar_id",
    "openalex_id",
    "role",
    "role_confidence",
    "quality_tier",
    "quality_score",
    "total_score",
    "topical_relevance",
    "semantic_similarity",
    "recency",
    "citation_influence",
    "citation_acceleration",
    "venue_quality",
    "methodological_importance",
    "benchmark_relevance",
    "dataset_relevance",
    "review_value",
    "critique_value",
    "reproducibility",
    "code_data",
    "oa_availability",
    "diversity",
    "real_world_relevance",
    "score_explanation",
]

EXCLUDED_COLUMNS = [
    "paper_id",
    "title",
    "year",
    "role",
    "quality_tier",
    "quality_score",
    "reason",
]


class RankingPipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def rank(self, run_id: str | None = None, profile: str | None = None) -> dict:
        init_db(self.settings)
        run = self._resolve_run(run_id)
        run_dir = self.settings.app.run_dir / run.run_id
        candidate_path = run_dir / "candidate_papers.csv"
        candidates = load_candidates(candidate_path)
        clusters, dedupe_manifest = deduplicate_candidates(candidates)
        selected_profile = profile or run.profile or self.settings.ranking.default_profile

        canonical_rows = []
        quality_rows = []
        ranked_rows = []
        excluded_rows = []
        persistence_records = []

        for cluster in clusters:
            role = classify_role(cluster, run.topic)
            quality = score_quality(cluster, role, run.topic)
            ranking = score_paper(cluster, role, quality, run.topic, selected_profile)
            canonical_row = cluster_to_export_row(cluster)
            canonical_rows.append(canonical_row)
            quality_rows.append(
                {
                    "paper_id": cluster.paper_id,
                    "tier": quality.tier,
                    "quality_score": quality.quality_score,
                    "reason": quality.reason,
                    "hard_flags": "; ".join(quality.hard_flags),
                }
            )
            row = {
                "paper_id": cluster.paper_id,
                "title": canonical_row["canonical_title"],
                "authors": canonical_row["authors"],
                "year": canonical_row["year"],
                "venue": canonical_row["venue"],
                "doi": canonical_row["doi"],
                "arxiv_id": canonical_row["arxiv_id"],
                "semantic_scholar_id": canonical_row["semantic_scholar_id"],
                "openalex_id": canonical_row["openalex_id"],
                "role": role.role,
                "role_confidence": role.confidence,
                "quality_tier": quality.tier,
                "quality_score": quality.quality_score,
                "total_score": ranking.total_score,
                "score_explanation": ranking.explanation,
                **ranking.features,
            }
            if quality.tier == "D":
                excluded_rows.append(
                    {
                        "paper_id": cluster.paper_id,
                        "title": canonical_row["canonical_title"],
                        "year": canonical_row["year"],
                        "role": role.role,
                        "quality_tier": quality.tier,
                        "quality_score": quality.quality_score,
                        "reason": quality.reason,
                    }
                )
            else:
                ranked_rows.append(row)
            persistence_records.append((cluster, role, quality, ranking, canonical_row))

        ranked_rows.sort(key=lambda r: r["total_score"], reverse=True)
        for idx, row in enumerate(ranked_rows, start=1):
            row["rank"] = idx

        _write_csv(run_dir / "canonical_papers.csv", CANONICAL_COLUMNS, canonical_rows)
        _write_csv(run_dir / "quality_tiers.csv", QUALITY_COLUMNS, quality_rows)
        _write_csv(run_dir / "ranked_papers.csv", RANKED_COLUMNS, ranked_rows)
        _write_csv(run_dir / "excluded_papers_manifest.csv", EXCLUDED_COLUMNS, excluded_rows)
        (run_dir / "deduplication_manifest.json").write_text(
            json.dumps(dedupe_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        self._persist(run.run_id, persistence_records)
        manifest = {
            "run_id": run.run_id,
            "topic": run.topic,
            "stage": "stage2_dedupe_rank_quality",
            "profile": selected_profile,
            "created_at": datetime.now(UTC).isoformat(),
            "candidate_count": len(candidates),
            "canonical_paper_count": len(clusters),
            "ranked_count": len(ranked_rows),
            "excluded_count": len(excluded_rows),
            "outputs": {
                "canonical_papers": str(run_dir / "canonical_papers.csv"),
                "ranked_papers": str(run_dir / "ranked_papers.csv"),
                "excluded_papers_manifest": str(run_dir / "excluded_papers_manifest.csv"),
                "deduplication_manifest": str(run_dir / "deduplication_manifest.json"),
                "quality_tiers": str(run_dir / "quality_tiers.csv"),
            },
        }
        (run_dir / "stage2_rank_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with session_scope(self.settings) as session:
            db_run = session.scalar(select(SearchRun).where(SearchRun.run_id == run.run_id))
            if db_run:
                db_run.status = "ranked_stage2"
                db_run.completed_at = datetime.now(UTC).isoformat()
        return manifest

    def _resolve_run(self, run_id: str | None) -> SearchRun:
        with session_scope(self.settings) as session:
            if run_id and run_id != "latest":
                run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            else:
                run = session.scalar(
                    select(SearchRun)
                    .where(SearchRun.status.in_(["discovery_completed", "ranked_stage2"]))
                    .order_by(desc(SearchRun.created_at))
                )
            if not run:
                raise FileNotFoundError("No Stage 1 discovery run found. Run 'sota discover' first.")
            # Detach a compact copy before the session closes.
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

    def _persist(self, run_id: str, records) -> None:
        with session_scope(self.settings) as session:
            # Re-ranking a run should be deterministic and idempotent.
            session.execute(delete(RankingScore).where(RankingScore.run_id == run_id))
            session.execute(delete(PaperRole).where(PaperRole.run_id == run_id))
            session.execute(delete(QualityTier).where(QualityTier.run_id == run_id))

            for cluster, role, quality, ranking, canonical_row in records:
                existing = session.scalar(
                    select(CanonicalPaper).where(CanonicalPaper.paper_id == cluster.paper_id)
                )
                if not existing:
                    session.add(
                        CanonicalPaper(
                            paper_id=cluster.paper_id,
                            canonical_title=canonical_row["canonical_title"],
                            normalized_title=canonical_row["normalized_title"],
                            year=canonical_row["year"],
                            publication_date=canonical_row["publication_date"],
                            venue=canonical_row["venue"],
                            abstract=canonical_row["abstract"],
                            paper_type=None,
                            language=None,
                        )
                    )
                else:
                    existing.canonical_title = canonical_row["canonical_title"]
                    existing.normalized_title = canonical_row["normalized_title"]
                    existing.year = canonical_row["year"]
                    existing.publication_date = canonical_row["publication_date"]
                    existing.venue = canonical_row["venue"]
                    existing.abstract = canonical_row["abstract"]
                    existing.updated_at = datetime.now(UTC).isoformat()

                for id_type, id_value in cluster.identifiers.items():
                    if not id_value:
                        continue
                    existing_id = session.scalar(
                        select(Identifier).where(
                            Identifier.id_type == id_type, Identifier.id_value == id_value
                        )
                    )
                    if not existing_id:
                        session.add(
                            Identifier(
                                identifier_id=new_id("id"),
                                paper_id=cluster.paper_id,
                                id_type=id_type,
                                id_value=id_value,
                                source="stage2_canonicalisation",
                                confidence=0.99,
                            )
                        )

                session.add(
                    PaperRole(
                        role_id=new_id("role"),
                        run_id=run_id,
                        paper_id=cluster.paper_id,
                        role=role.role,
                        confidence=role.confidence,
                        evidence=role.evidence,
                        method=role.method,
                    )
                )
                session.add(
                    QualityTier(
                        tier_id=new_id("tier"),
                        run_id=run_id,
                        paper_id=cluster.paper_id,
                        tier=quality.tier,
                        quality_score=quality.quality_score,
                        reason=quality.reason,
                        hard_flags_json=json.dumps(quality.hard_flags),
                    )
                )
                session.add(
                    RankingScore(
                        ranking_id=new_id("rank"),
                        run_id=run_id,
                        paper_id=cluster.paper_id,
                        total_score=ranking.total_score,
                        topical_relevance=ranking.features["topical_relevance"],
                        semantic_similarity=ranking.features["semantic_similarity"],
                        recency=ranking.features["recency"],
                        citation_influence=ranking.features["citation_influence"],
                        citation_acceleration=ranking.features["citation_acceleration"],
                        venue_quality=ranking.features["venue_quality"],
                        methodological_importance=ranking.features["methodological_importance"],
                        benchmark_relevance=ranking.features["benchmark_relevance"],
                        dataset_relevance=ranking.features["dataset_relevance"],
                        review_value=ranking.features["review_value"],
                        critique_value=ranking.features["critique_value"],
                        reproducibility=ranking.features["reproducibility"],
                        code_data=ranking.features["code_data"],
                        oa_availability=ranking.features["oa_availability"],
                        diversity=ranking.features["diversity"],
                        real_world_relevance=ranking.features["real_world_relevance"],
                        explanation=ranking.explanation,
                    )
                )


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fieldnames})
