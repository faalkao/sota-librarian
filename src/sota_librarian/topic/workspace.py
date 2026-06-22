"""Topic workspace management for Stage 8."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from sota_librarian.config import Settings
from sota_librarian.db.models import (
    CanonicalPaper,
    TopicPaperLink,
    TopicQueryPlan,
    TopicWorkspace,
    utc_now_iso,
)
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.topic.facets import default_exclusion_criteria, default_inclusion_criteria
from sota_librarian.topic.high_recall_planner import build_low_emission_rice_query_plan


@dataclass(frozen=True)
class TopicWorkspaceResult:
    topic_id: str
    topic: str
    workspace_dir: Path
    manifest_path: Path
    query_plan_path: Path


def normalize_topic(topic: str) -> str:
    return re.sub(r"\s+", " ", topic.strip().lower())


def slugify_topic(topic: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", normalize_topic(topic))
    return slug.strip("_")[:80] or "topic"


class TopicWorkspaceService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def create_topic(self, topic: str, profile: str = "low_emission_rice") -> TopicWorkspaceResult:
        init_db(self.settings)
        topic_id = f"topic_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:8]}"
        workspace_dir = self.settings.app.data_dir / "topics" / f"{topic_id}_{slugify_topic(topic)}"
        workspace_dir.mkdir(parents=True, exist_ok=True)
        plan_path = workspace_dir / "high_recall_query_plan.json"
        manifest_path = workspace_dir / "topic_workspace_manifest.json"

        plan = build_low_emission_rice_query_plan(topic)
        plan.write(plan_path)
        inclusion = default_inclusion_criteria()
        exclusion = default_exclusion_criteria()
        manifest = {
            "topic_id": topic_id,
            "topic": topic,
            "profile": profile,
            "created_at": datetime.now(UTC).isoformat(),
            "workspace_dir": str(workspace_dir),
            "query_plan": str(plan_path),
            "inclusion_criteria": inclusion,
            "exclusion_criteria": exclusion,
            "stage": "stage8_topic_workspace",
        }
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

        with session_scope(self.settings) as session:
            session.add(
                TopicWorkspace(
                    topic_id=topic_id,
                    topic=topic,
                    normalized_topic=normalize_topic(topic),
                    profile=profile,
                    inclusion_criteria=inclusion,
                    exclusion_criteria=exclusion,
                    workspace_dir=str(workspace_dir),
                    created_at=utc_now_iso(),
                    updated_at=utc_now_iso(),
                )
            )
            session.add(
                TopicQueryPlan(
                    query_plan_id=f"tqp_{uuid4().hex[:12]}",
                    topic_id=topic_id,
                    facets_json=json.dumps(plan.core_facets + plan.intervention_facets + plan.mrv_ghg_facets),
                    synonyms_json=json.dumps(plan.synonyms),
                    acronyms_json=json.dumps(plan.acronyms),
                    query_families_json=json.dumps([q.__dict__ for q in plan.query_families]),
                    source_queries_json=json.dumps(plan.source_specific_queries),
                    exclusion_terms_json=json.dumps(plan.exclusion_terms),
                    seed_papers_json=json.dumps([]),
                    plan_path=str(plan_path),
                )
            )
        return TopicWorkspaceResult(topic_id, topic, workspace_dir, manifest_path, plan_path)

    def list_topics(self) -> list[dict]:
        init_db(self.settings)
        with session_scope(self.settings) as session:
            rows = session.scalars(select(TopicWorkspace).order_by(TopicWorkspace.created_at.desc())).all()
            return [
                {
                    "topic_id": r.topic_id,
                    "topic": r.topic,
                    "profile": r.profile,
                    "active": r.active,
                    "workspace_dir": r.workspace_dir,
                    "created_at": r.created_at,
                }
                for r in rows
            ]

    def get_topic(self, topic_id: str) -> TopicWorkspace:
        with session_scope(self.settings) as session:
            topic = session.scalar(select(TopicWorkspace).where(TopicWorkspace.topic_id == topic_id))
            if not topic:
                raise FileNotFoundError(f"Topic workspace not found: {topic_id}")
            return TopicWorkspace(
                topic_id=topic.topic_id,
                topic=topic.topic,
                normalized_topic=topic.normalized_topic,
                description=topic.description,
                profile=topic.profile,
                inclusion_criteria=topic.inclusion_criteria,
                exclusion_criteria=topic.exclusion_criteria,
                workspace_dir=topic.workspace_dir,
                active=topic.active,
                created_at=topic.created_at,
                updated_at=topic.updated_at,
            )

    def switch_topic(self, topic_id: str) -> dict:
        topic = self.get_topic(topic_id)
        state_path = self.settings.app.data_dir / "topics" / "active_topic.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"topic_id": topic.topic_id, "topic": topic.topic, "switched_at": datetime.now(UTC).isoformat()}
        state_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return payload

    def link_paper(self, topic_id: str, paper_id: str, run_id: str | None = None, status: str = "candidate") -> None:
        with session_scope(self.settings) as session:
            exists = session.scalar(select(CanonicalPaper).where(CanonicalPaper.paper_id == paper_id))
            if not exists:
                raise FileNotFoundError(f"Canonical paper not found: {paper_id}")
            link = session.scalar(
                select(TopicPaperLink).where(TopicPaperLink.topic_id == topic_id, TopicPaperLink.paper_id == paper_id)
            )
            if link:
                link.latest_run_id = run_id
                link.status = status
                link.updated_at = utc_now_iso()
            else:
                session.add(
                    TopicPaperLink(
                        topic_paper_link_id=f"tpl_{uuid4().hex[:12]}",
                        topic_id=topic_id,
                        paper_id=paper_id,
                        first_seen_run_id=run_id,
                        latest_run_id=run_id,
                        status=status,
                    )
                )
