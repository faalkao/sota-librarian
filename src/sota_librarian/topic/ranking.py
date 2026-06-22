"""Topic-specific ranking output pipeline."""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from sota_librarian.config import Settings
from sota_librarian.db.models import TopicWorkspace
from sota_librarian.db.session import session_scope
from sota_librarian.relevance.review_queue import queue_rows, write_review_queue_csv
from sota_librarian.relevance.scoring import rank_topic


def run_topic_ranking(settings: Settings, topic_id: str) -> dict:
    topic = _topic(settings, topic_id)
    workspace_dir = Path(topic.workspace_dir or settings.app.data_dir / "topics" / topic_id)
    workspace_dir.mkdir(parents=True, exist_ok=True)
    result = rank_topic(settings, topic_id)
    ranked_path = workspace_dir / "topic_ranked_papers.csv"
    relevance_path = workspace_dir / "topic_relevance_scores.csv"
    excluded_path = workspace_dir / "topic_excluded_papers.csv"
    queue_path = workspace_dir / "uncertain_relevance_queue.csv"
    _write_csv(ranked_path, ["rank", "paper_id", "title", "year", "venue", "topic_tier", "total_score", "relevance_score", "explanation"], result["ranked"])
    _write_csv(relevance_path, list(result["relevance"][0].keys()) if result["relevance"] else ["paper_id", "title"], result["relevance"])
    _write_csv(excluded_path, ["paper_id", "title", "tier", "reason"], result["excluded"])
    qrows = queue_rows(settings, topic_id)
    if not qrows and result["queue"]:
        qrows = result["queue"]
    write_review_queue_csv(qrows, queue_path)
    review_path = workspace_dir / "topic_review_decisions.csv"
    _export_review_decisions(settings, topic_id, review_path)
    manifest = {
        "topic_id": topic_id,
        "topic": topic.topic,
        "stage": "stage8_topic_ranking",
        "created_at": datetime.now(UTC).isoformat(),
        "ranked_count": len(result["ranked"]),
        "excluded_count": len(result["excluded"]),
        "uncertain_count": len(qrows),
        "outputs": {
            "topic_ranked_papers": str(ranked_path),
            "topic_relevance_scores": str(relevance_path),
            "topic_excluded_papers": str(excluded_path),
            "uncertain_relevance_queue": str(queue_path),
            "topic_review_decisions": str(review_path),
        },
    }
    (workspace_dir / "stage8_topic_ranking_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def _topic(settings: Settings, topic_id: str) -> TopicWorkspace:
    with session_scope(settings) as session:
        topic = session.scalar(select(TopicWorkspace).where(TopicWorkspace.topic_id == topic_id))
        if not topic:
            raise FileNotFoundError(f"Topic workspace not found: {topic_id}")
        return TopicWorkspace(topic_id=topic.topic_id, topic=topic.topic, normalized_topic=topic.normalized_topic, profile=topic.profile, workspace_dir=topic.workspace_dir)


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in columns})


def _export_review_decisions(settings: Settings, topic_id: str, path: Path) -> None:
    from sota_librarian.db.models import TopicReviewDecision

    cols = ["decision_id", "topic_id", "paper_id", "decision", "reason", "reviewer", "weight", "created_at"]
    with session_scope(settings) as session:
        rows = session.scalars(select(TopicReviewDecision).where(TopicReviewDecision.topic_id == topic_id)).all()
        with path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=cols)
            writer.writeheader()
            for r in rows:
                writer.writerow({c: getattr(r, c) for c in cols})
