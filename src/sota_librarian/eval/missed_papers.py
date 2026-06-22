"""Missed-paper diagnostics for golden topics."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from uuid import uuid4

import yaml
from sqlalchemy import select

from sota_librarian.config import Settings
from sota_librarian.db.models import MissedPaperDiagnostic, TopicWorkspace
from sota_librarian.db.session import session_scope
from sota_librarian.ranking.features import title_similarity


def missed_diagnostics(settings: Settings, topic_id: str, golden_path: Path) -> dict:
    golden = yaml.safe_load(golden_path.read_text(encoding="utf-8")) or {}
    topic = _topic(settings, topic_id)
    workspace_dir = Path(topic.workspace_dir or settings.app.data_dir / "topics" / topic_id)
    ranked_path = workspace_dir / "topic_ranked_papers.csv"
    excluded_path = workspace_dir / "topic_excluded_papers.csv"
    ranked = _read_csv(ranked_path) if ranked_path.exists() else []
    excluded = _read_csv(excluded_path) if excluded_path.exists() else []
    all_seen = ranked + excluded
    rows = []
    for seed in golden.get("seed_papers", []) or []:
        title = seed.get("title", "")
        best = max(all_seen, key=lambda r: title_similarity(title, r.get("title", "")) if title else 0.0, default={})
        sim = title_similarity(title, best.get("title", "")) if best else 0.0
        if sim >= 0.82:
            if best in excluded:
                diagnostic = "found_but_excluded_by_topic_relevance"
            elif int(best.get("rank") or 999999) > 300:
                diagnostic = "found_but_ranked_too_low"
            else:
                continue
        else:
            diagnostic = "not_found_by_current_sources_or_query_plan"
        row = {"expected_title": title, "expected_category": seed.get("category", ""), "diagnostic": diagnostic, "best_match_title": best.get("title", ""), "best_similarity": sim, "detail": "Use source contribution and query plan to decide whether a new source/query/seed paper is needed."}
        rows.append(row)
        with session_scope(settings) as session:
            session.add(MissedPaperDiagnostic(diagnostic_id=f"mpd_{uuid4().hex[:12]}", topic_id=topic_id, expected_title=title, expected_category=seed.get("category"), matched_paper_id=best.get("paper_id"), diagnostic=diagnostic, detail=json.dumps(row)))
    csv_path = workspace_dir / "missed_paper_diagnostics.csv"
    md_path = workspace_dir / "missed_paper_diagnostics.md"
    _write_csv(csv_path, rows)
    md_path.write_text(_render_md(topic.topic, rows), encoding="utf-8")
    return {"topic_id": topic_id, "missed_count": len(rows), "csv": str(csv_path), "markdown": str(md_path)}


def _topic(settings: Settings, topic_id: str) -> TopicWorkspace:
    with session_scope(settings) as session:
        topic = session.scalar(select(TopicWorkspace).where(TopicWorkspace.topic_id == topic_id))
        if not topic:
            raise FileNotFoundError(f"Topic workspace not found: {topic_id}")
        return TopicWorkspace(topic_id=topic.topic_id, topic=topic.topic, normalized_topic=topic.normalized_topic, workspace_dir=topic.workspace_dir, profile=topic.profile)


def _read_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, rows: list[dict]) -> None:
    cols = ["expected_title", "expected_category", "diagnostic", "best_match_title", "best_similarity", "detail"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in cols})


def _render_md(topic: str, rows: list[dict]) -> str:
    lines = [f"# Missed Paper Diagnostics — {topic}", "", f"Missed/diagnostic items: {len(rows)}", ""]
    for row in rows:
        lines.append(f"## {row['expected_title']}")
        lines.append(f"- Category: {row.get('expected_category','')}")
        lines.append(f"- Diagnostic: {row['diagnostic']}")
        lines.append(f"- Best current match: {row.get('best_match_title','')} ({row.get('best_similarity',0):.2f})")
        lines.append("")
    return "\n".join(lines)
