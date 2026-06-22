"""Human review queue actions."""

from __future__ import annotations

import csv
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select

from sota_librarian.config import Settings
from sota_librarian.db.models import CanonicalPaper, TopicReviewDecision, UncertainRelevanceQueue
from sota_librarian.db.session import session_scope

VALID_DECISIONS = {"accept", "reject", "boost", "demote", "request_access"}


def add_review_decision(settings: Settings, topic_id: str, paper_id: str, decision: str, reason: str | None = None, reviewer: str = "user") -> dict:
    if decision not in VALID_DECISIONS:
        raise ValueError(f"Invalid decision {decision!r}; expected one of {sorted(VALID_DECISIONS)}")
    with session_scope(settings) as session:
        session.add(TopicReviewDecision(decision_id=f"trd_{uuid4().hex[:12]}", topic_id=topic_id, paper_id=paper_id, decision=decision, reason=reason, reviewer=reviewer, created_at=datetime.now(UTC).isoformat()))
        for item in session.scalars(select(UncertainRelevanceQueue).where(UncertainRelevanceQueue.topic_id == topic_id, UncertainRelevanceQueue.paper_id == paper_id)).all():
            item.status = "resolved"
            item.updated_at = datetime.now(UTC).isoformat()
    return {"topic_id": topic_id, "paper_id": paper_id, "decision": decision, "reason": reason}


def queue_rows(settings: Settings, topic_id: str) -> list[dict]:
    with session_scope(settings) as session:
        rows = session.scalars(select(UncertainRelevanceQueue).where(UncertainRelevanceQueue.topic_id == topic_id).order_by(UncertainRelevanceQueue.created_at.desc())).all()
        output = []
        for row in rows:
            paper = session.scalar(select(CanonicalPaper).where(CanonicalPaper.paper_id == row.paper_id))
            output.append({
                "queue_id": row.queue_id,
                "topic_id": row.topic_id,
                "paper_id": row.paper_id,
                "title": paper.canonical_title if paper else "",
                "uncertainty_type": row.uncertainty_type,
                "reason": row.reason or "",
                "suggested_action": row.suggested_action or "",
                "status": row.status,
            })
        return output


def write_review_queue_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ["queue_id", "topic_id", "paper_id", "title", "uncertainty_type", "reason", "suggested_action", "status"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in cols})
