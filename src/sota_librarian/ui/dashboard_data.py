"""Data-loading helpers for the Stage 7 Streamlit dashboard.

These helpers avoid importing Streamlit so they remain unit-testable and usable
from future FastAPI endpoints.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from sqlalchemy import desc, select

from sota_librarian.config import Settings
from sota_librarian.db.models import OrganisationalAccessRequest, SearchRun, TopicMonitor, UpdateEvent
from sota_librarian.db.session import session_scope


def list_runs(settings: Settings, limit: int = 50) -> list[dict[str, Any]]:
    with session_scope(settings) as session:
        runs = list(session.scalars(select(SearchRun).order_by(desc(SearchRun.created_at)).limit(limit)))
        return [
            {
                "run_id": run.run_id,
                "topic": run.topic,
                "status": run.status,
                "created_at": run.created_at,
                "completed_at": run.completed_at,
                "source_set": run.source_set,
            }
            for run in runs
        ]


def load_run_outputs(settings: Settings, run_id: str) -> dict[str, Any]:
    run_dir = settings.app.run_dir / run_id
    outputs = {
        "run_dir": str(run_dir),
        "candidate_papers": _read_csv(run_dir / "candidate_papers.csv"),
        "ranked_papers": _read_csv(run_dir / "ranked_papers.csv"),
        "quality_tiers": _read_csv(run_dir / "quality_tiers.csv"),
        "critical_missing_papers": _read_csv(run_dir / "critical_missing_papers.csv"),
        "legal_download_manifest": _read_json(run_dir / "legal_download_manifest.json"),
        "stage6_strategy_manifest": _read_json(run_dir / "stage6_strategy_manifest.json"),
        "latest_change_reports": list_change_reports(run_dir),
    }
    return outputs


def list_access_queue(settings: Settings, run_id: str | None = None) -> list[dict[str, Any]]:
    with session_scope(settings) as session:
        stmt = select(OrganisationalAccessRequest).order_by(OrganisationalAccessRequest.created_at.desc())
        if run_id:
            stmt = stmt.where(OrganisationalAccessRequest.run_id == run_id)
        items = list(session.scalars(stmt))
        return [
            {
                "priority": item.priority,
                "status": item.status,
                "title": item.title,
                "year": item.year,
                "venue": item.venue,
                "doi": item.doi,
                "paper_role": item.paper_role,
                "ranking_score": item.ranking_score,
                "suggested_route": item.suggested_route,
            }
            for item in items
        ]


def list_monitors(settings: Settings) -> list[dict[str, Any]]:
    with session_scope(settings) as session:
        monitors = list(session.scalars(select(TopicMonitor).order_by(desc(TopicMonitor.created_at))))
        return [
            {
                "monitor_id": mon.monitor_id,
                "topic": mon.topic,
                "baseline_run_id": mon.baseline_run_id,
                "cadence": mon.cadence,
                "enabled": bool(mon.enabled),
                "last_run_id": mon.last_run_id,
                "created_at": mon.created_at,
                "updated_at": mon.updated_at,
            }
            for mon in monitors
        ]


def list_update_events(settings: Settings, limit: int = 100) -> list[dict[str, Any]]:
    with session_scope(settings) as session:
        events = list(session.scalars(select(UpdateEvent).order_by(desc(UpdateEvent.created_at)).limit(limit)))
        return [
            {
                "event_type": event.event_type,
                "paper_title": event.paper_title,
                "importance": event.importance,
                "baseline_run_id": event.baseline_run_id,
                "update_run_id": event.update_run_id,
                "created_at": event.created_at,
                "manifest_path": event.manifest_path,
            }
            for event in events
        ]


def list_change_reports(run_dir: Path) -> list[dict[str, str]]:
    monitor_dir = run_dir / "monitor"
    if not monitor_dir.exists():
        return []
    reports: list[dict[str, str]] = []
    for path in sorted(monitor_dir.glob("update_*/stage7_update_manifest.json"), reverse=True):
        data = _read_json(path)
        outputs = data.get("outputs", {}) if isinstance(data, dict) else {}
        reports.append(
            {
                "manifest": str(path),
                "what_changed": outputs.get("what_changed", ""),
                "new_papers": outputs.get("new_papers", ""),
            }
        )
    return reports


def _read_csv(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _read_json(path: Path) -> dict[str, Any] | list[Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"error": f"Invalid JSON: {path}"}
