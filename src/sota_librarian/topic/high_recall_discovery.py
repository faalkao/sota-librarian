"""Stage 8 high-recall discovery orchestration."""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from sota_librarian.config import Settings
from sota_librarian.db.models import (
    ErrorWarning,
    RawSourceResult,
    SearchRun,
    SourceContributionStat,
    SourceQuery as SourceQueryModel,
    TopicPaperLink,
    TopicQueryPlan,
    TopicWorkspace,
)
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.discovery.pipeline import CANDIDATE_COLUMNS, _write_candidates_csv
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.ranking.pipeline import RankingPipeline
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceQuery
from sota_librarian.sources.registry import create_adapter, validate_sources
from sota_librarian.topic.high_recall_planner import build_low_emission_rice_query_plan


class HighRecallDiscoveryPipeline:
    def __init__(self, settings: Settings, http: ScholarlyHTTPClient | None = None) -> None:
        self.settings = settings
        self.http = http or ScholarlyHTTPClient(settings)

    def discover(self, topic_id: str, source_names: list[str], max_results: int = 100) -> dict:
        init_db(self.settings)
        source_names = validate_sources(source_names)
        topic = self._load_topic(topic_id)
        workspace_dir = Path(topic.workspace_dir or self.settings.app.data_dir / "topics" / topic.topic_id)
        workspace_dir.mkdir(parents=True, exist_ok=True)
        plan = build_low_emission_rice_query_plan(topic.topic)
        plan_path = workspace_dir / "high_recall_query_plan.json"
        plan.write(plan_path)
        run_id = f"run_highrecall_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:8]}"
        run_dir = self.settings.app.run_dir / run_id
        raw_dir = run_dir / "raw_results"
        raw_dir.mkdir(parents=True, exist_ok=True)
        with session_scope(self.settings) as session:
            session.add(SearchRun(run_id=run_id, topic=topic.topic, profile="low_emission_rice", config_hash="stage8_high_recall", status="high_recall_started", source_set=",".join(source_names), notes=f"Stage 8 high-recall discovery for topic {topic_id}."))
            session.add(TopicQueryPlan(query_plan_id=f"tqp_{uuid4().hex[:12]}", topic_id=topic_id, run_id=run_id, facets_json=json.dumps(plan.core_facets + plan.intervention_facets + plan.mrv_ghg_facets), synonyms_json=json.dumps(plan.synonyms), acronyms_json=json.dumps(plan.acronyms), query_families_json=json.dumps([q.__dict__ for q in plan.query_families]), source_queries_json=json.dumps(plan.source_specific_queries), exclusion_terms_json=json.dumps(plan.exclusion_terms), seed_papers_json=json.dumps([]), plan_path=str(plan_path)))
        candidates: list[NormalisedCandidate] = []
        source_manifest: dict[str, dict] = {}
        for source in source_names:
            adapter = create_adapter(source, self.http, self.settings)
            if not adapter.supports_topic_search:
                source_manifest[source] = {"source": source, "status": "manual_or_enrichment_only", "raw_records": 0, "normalised_candidates": 0, "queries": 0}
                continue
            query_texts = plan.source_specific_queries.get(source) or [topic.topic]
            query_texts = query_texts[: max(1, min(8, max_results))]
            source_candidates: list[NormalisedCandidate] = []
            raw_count = 0
            failed = 0
            for query_text in query_texts:
                query = SourceQuery(source=source, query_text=query_text, max_results=max(1, min(max_results, 25)), query_type="stage8_high_recall", facet="low_emission_rice")
                source_query_id = f"sq_{uuid4().hex[:12]}"
                with session_scope(self.settings) as session:
                    session.add(SourceQueryModel(source_query_id=source_query_id, run_id=run_id, source=source, query_text=query_text, query_type=query.query_type, facet=query.facet, executed_at=datetime.now(UTC).isoformat(), status="started", result_count=0))
                try:
                    raw_records = adapter.search(query)
                except Exception as exc:  # noqa: BLE001
                    failed += 1
                    self._record_source_failure(run_id, source_query_id, source, query_text, exc, raw_dir)
                    continue
                raw_count += len(raw_records)
                (raw_dir / f"{source}_{source_query_id}.json").write_text(json.dumps([r.raw for r in raw_records], indent=2, ensure_ascii=False), encoding="utf-8")
                with session_scope(self.settings) as session:
                    for raw in raw_records:
                        raw_result_id = f"raw_{uuid4().hex[:12]}"
                        session.add(self._raw_model(raw_result_id, run_id, source_query_id, raw))
                        candidate = adapter.normalise(raw)
                        data = asdict(candidate)
                        data["raw_result_id"] = raw_result_id
                        source_candidates.append(NormalisedCandidate(**data))
                    sq = session.scalar(select(SourceQueryModel).where(SourceQueryModel.source_query_id == source_query_id))
                    if sq:
                        sq.status = "completed"
                        sq.result_count = len(raw_records)
            candidates.extend(source_candidates)
            source_manifest[source] = {"source": source, "status": "completed" if failed == 0 else "partial_failed", "queries": len(query_texts), "failed_queries": failed, "raw_records": raw_count, "normalised_candidates": len(source_candidates)}
        _write_candidates_csv(run_dir / "candidate_papers.csv", candidates)
        (run_dir / "source_manifest.json").write_text(json.dumps(source_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        # Reuse Stage 2 canonicalisation/persistence to keep the global library consistent.
        rank_manifest = RankingPipeline(self.settings).rank(run_id=run_id, profile="low_emission_rice")
        linked_count = self._link_ranked_papers(topic_id, run_id, run_dir / "canonical_papers.csv")
        source_report_path = workspace_dir / "source_contribution_report.csv"
        self._write_source_contribution(topic_id, run_id, source_manifest, source_report_path)
        manifest = {
            "topic_id": topic_id,
            "run_id": run_id,
            "topic": topic.topic,
            "stage": "stage8_high_recall_discovery",
            "created_at": datetime.now(UTC).isoformat(),
            "candidate_count": len(candidates),
            "linked_paper_count": linked_count,
            "source_manifest": source_manifest,
            "stage2_rank_manifest": rank_manifest,
            "outputs": {
                "high_recall_query_plan": str(plan_path),
                "candidate_papers": str(run_dir / "candidate_papers.csv"),
                "source_manifest": str(run_dir / "source_manifest.json"),
                "source_contribution_report": str(source_report_path),
            },
        }
        (workspace_dir / "topic_workspace_manifest.json").write_text(json.dumps({"topic_id": topic_id, "topic": topic.topic, "latest_high_recall_run_id": run_id, "workspace_dir": str(workspace_dir), "high_recall_query_plan": str(plan_path), "source_contribution_report": str(source_report_path)}, indent=2), encoding="utf-8")
        (run_dir / "stage8_high_recall_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        with session_scope(self.settings) as session:
            db_run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            if db_run:
                db_run.status = "high_recall_completed"
                db_run.completed_at = datetime.now(UTC).isoformat()
        return manifest

    def _load_topic(self, topic_id: str) -> TopicWorkspace:
        with session_scope(self.settings) as session:
            topic = session.scalar(select(TopicWorkspace).where(TopicWorkspace.topic_id == topic_id))
            if not topic:
                raise FileNotFoundError(f"Topic workspace not found: {topic_id}")
            return TopicWorkspace(topic_id=topic.topic_id, topic=topic.topic, normalized_topic=topic.normalized_topic, profile=topic.profile, inclusion_criteria=topic.inclusion_criteria, exclusion_criteria=topic.exclusion_criteria, workspace_dir=topic.workspace_dir, active=topic.active, created_at=topic.created_at, updated_at=topic.updated_at)

    def _link_ranked_papers(self, topic_id: str, run_id: str, canonical_csv: Path) -> int:
        count = 0
        with canonical_csv.open("r", encoding="utf-8", newline="") as f, session_scope(self.settings) as session:
            for row in csv.DictReader(f):
                paper_id = row["paper_id"]
                existing = session.scalar(select(TopicPaperLink).where(TopicPaperLink.topic_id == topic_id, TopicPaperLink.paper_id == paper_id))
                if existing:
                    existing.latest_run_id = run_id
                    existing.updated_at = datetime.now(UTC).isoformat()
                else:
                    session.add(TopicPaperLink(topic_paper_link_id=f"tpl_{uuid4().hex[:12]}", topic_id=topic_id, paper_id=paper_id, first_seen_run_id=run_id, latest_run_id=run_id, status="candidate"))
                count += 1
        return count

    def _write_source_contribution(self, topic_id: str, run_id: str, manifest: dict, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        cols = ["source", "status", "queries", "failed_queries", "raw_records", "normalised_candidates", "canonical_records", "topic_relevant", "tier_a_count", "tier_b_count", "excluded_count", "unique_added_count"]
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=cols)
            writer.writeheader()
            for source, m in manifest.items():
                row = {"source": source, "status": m.get("status", ""), "queries": m.get("queries", 0), "failed_queries": m.get("failed_queries", 0), "raw_records": m.get("raw_records", 0), "normalised_candidates": m.get("normalised_candidates", 0), "canonical_records": m.get("normalised_candidates", 0), "topic_relevant": 0, "tier_a_count": 0, "tier_b_count": 0, "excluded_count": 0, "unique_added_count": m.get("normalised_candidates", 0)}
                writer.writerow(row)
                with session_scope(self.settings) as session:
                    session.add(SourceContributionStat(stat_id=f"scs_{uuid4().hex[:12]}", topic_id=topic_id, run_id=run_id, source=source, raw_records=int(row["raw_records"]), normalised_candidates=int(row["normalised_candidates"]), canonical_records=int(row["canonical_records"]), topic_relevant=int(row["topic_relevant"]), unique_added_count=int(row["unique_added_count"])))

    def _raw_model(self, raw_result_id: str, run_id: str, source_query_id: str, raw: RawSourceRecord) -> RawSourceResult:
        payload = json.dumps(raw.raw, ensure_ascii=False, sort_keys=True)
        return RawSourceResult(raw_result_id=raw_result_id, run_id=run_id, source_query_id=source_query_id, source=raw.source, source_record_id=raw.source_record_id, raw_payload=payload, payload_hash=hashlib.sha256(payload.encode("utf-8")).hexdigest())

    def _record_source_failure(self, run_id: str, source_query_id: str, source: str, query_text: str, exc: Exception, raw_dir: Path) -> None:
        failure = {"source": source, "query": query_text, "status": "failed", "error_type": type(exc).__name__, "error": str(exc), "recorded_at": datetime.now(UTC).isoformat()}
        (raw_dir / f"{source}_{source_query_id}_failed.json").write_text(json.dumps(failure, indent=2), encoding="utf-8")
        with session_scope(self.settings) as session:
            sq = session.scalar(select(SourceQueryModel).where(SourceQueryModel.source_query_id == source_query_id))
            if sq:
                sq.status = "failed"
                sq.result_count = 0
            session.add(ErrorWarning(event_id=f"err_{uuid4().hex[:12]}", run_id=run_id, module=f"stage8.discovery.{source}", severity="warning", message="Stage 8 source failed; continuing with remaining sources.", detail=f"{type(exc).__name__}: {exc}"))
