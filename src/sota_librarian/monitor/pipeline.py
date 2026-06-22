"""Stage 7 monitoring/update workflow.

This module preserves run history. An update never mutates the baseline run; it
creates a new discovery run when requested, compares outputs, writes a change
report, and records update events.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import desc, select

from sota_librarian.config import Settings
from sota_librarian.db.models import ErrorWarning, SearchRun, TopicMonitor, UpdateEvent
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.discovery.pipeline import DiscoveryService
from sota_librarian.monitor.diff import diff_fingerprints, load_paper_fingerprints
from sota_librarian.monitor.models import MonitorCreationResult, UpdateResult
from sota_librarian.monitor.render import write_change_report
from sota_librarian.sources.registry import validate_sources


class MonitorPipeline:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def add_monitor(self, run_id: str = "latest", cadence: str = "weekly", enabled: bool = True) -> MonitorCreationResult:
        init_db(self.settings)
        run = self._resolve_run(run_id)
        monitor_id = f"mon_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:8]}"
        output_dir = self.settings.app.run_dir / run.run_id / "monitor"
        output_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = output_dir / "monitor_manifest.json"
        manifest = {
            "monitor_id": monitor_id,
            "topic": run.topic,
            "baseline_run_id": run.run_id,
            "cadence": cadence,
            "enabled": enabled,
            "created_at": datetime.now(UTC).isoformat(),
            "next_manual_command": f"sota update --monitor {monitor_id}",
        }
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        with session_scope(self.settings) as session:
            session.add(
                TopicMonitor(
                    monitor_id=monitor_id,
                    topic=run.topic,
                    baseline_run_id=run.run_id,
                    cadence=cadence,
                    enabled=1 if enabled else 0,
                    last_run_id=run.run_id,
                    manifest_path=str(manifest_path),
                    created_at=datetime.now(UTC).isoformat(),
                    updated_at=datetime.now(UTC).isoformat(),
                )
            )
        return MonitorCreationResult(
            monitor_id=monitor_id,
            topic=run.topic,
            baseline_run_id=run.run_id,
            cadence=cadence,
            manifest_path=str(manifest_path),
        )

    def update(
        self,
        monitor_id: str | None = "latest",
        run_id: str | None = None,
        sources: list[str] | None = None,
        max_results: int | None = None,
        execute_discovery: bool = True,
    ) -> UpdateResult:
        init_db(self.settings)
        monitor = self._resolve_monitor(monitor_id) if not run_id else None
        baseline = self._resolve_run(run_id or (monitor.baseline_run_id if monitor else "latest"))
        baseline_dir = self.settings.app.run_dir / baseline.run_id
        update_run_id: str | None = None
        topic = baseline.topic

        if execute_discovery:
            source_names = validate_sources(sources or self.settings.monitoring.default_update_sources)
            manifest = DiscoveryService(self.settings).discover(
                topic=topic,
                source_names=source_names,
                max_results=max_results,
            )
            update_run_id = manifest["run_id"]
            update_dir = self.settings.app.run_dir / update_run_id
        else:
            # Useful for tests or when candidate_papers.csv was supplied manually.
            update_dir = baseline_dir

        baseline_fps = load_paper_fingerprints(baseline_dir)
        update_fps = load_paper_fingerprints(update_dir)
        new, removed, unchanged = diff_fingerprints(baseline_fps, update_fps)

        report_parent = baseline_dir / "monitor" / f"update_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:6]}"
        outputs = write_change_report(report_parent, topic, baseline.run_id, update_run_id, new, removed, unchanged)
        manifest_path = outputs["manifest"]

        self._persist_update_events(
            monitor_id=monitor.monitor_id if monitor else None,
            baseline_run_id=baseline.run_id,
            update_run_id=update_run_id,
            new=new,
            removed=removed,
            unchanged_count=len(unchanged),
            manifest_path=manifest_path,
        )
        if monitor and update_run_id:
            self._update_monitor_last_run(monitor.monitor_id, update_run_id)

        if not baseline_fps:
            self._warn(baseline.run_id, "Baseline run has no ranked_papers.csv or candidate_papers.csv for comparison.")
        if not update_fps:
            self._warn(update_run_id or baseline.run_id, "Update run has no comparable paper output.")

        return UpdateResult(
            monitor_id=monitor.monitor_id if monitor else None,
            baseline_run_id=baseline.run_id,
            update_run_id=update_run_id,
            topic=topic,
            new_count=len(new),
            removed_count=len(removed),
            unchanged_count=len(unchanged),
            changed_report_path=outputs["what_changed"],
            manifest_path=manifest_path,
        )

    def _resolve_run(self, run_id: str | None) -> SearchRun:
        with session_scope(self.settings) as session:
            if run_id and run_id != "latest":
                run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            else:
                run = session.scalar(select(SearchRun).order_by(desc(SearchRun.created_at)))
            if not run:
                raise FileNotFoundError("No run found. Run 'sota discover' first.")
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

    def _resolve_monitor(self, monitor_id: str | None) -> TopicMonitor:
        with session_scope(self.settings) as session:
            if monitor_id and monitor_id != "latest":
                monitor = session.scalar(select(TopicMonitor).where(TopicMonitor.monitor_id == monitor_id))
            else:
                monitor = session.scalar(select(TopicMonitor).order_by(desc(TopicMonitor.created_at)))
            if not monitor:
                raise FileNotFoundError("No monitor found. Run 'sota monitor-add --run latest' first, or use 'sota update --run <run_id>'.")
            return TopicMonitor(
                monitor_id=monitor.monitor_id,
                topic=monitor.topic,
                baseline_run_id=monitor.baseline_run_id,
                cadence=monitor.cadence,
                enabled=monitor.enabled,
                last_run_id=monitor.last_run_id,
                manifest_path=monitor.manifest_path,
                created_at=monitor.created_at,
                updated_at=monitor.updated_at,
            )

    def _persist_update_events(
        self,
        monitor_id: str | None,
        baseline_run_id: str,
        update_run_id: str | None,
        new,
        removed,
        unchanged_count: int,
        manifest_path: str,
    ) -> None:
        with session_scope(self.settings) as session:
            for paper in new:
                session.add(
                    UpdateEvent(
                        event_id=f"upd_{uuid4().hex}",
                        monitor_id=monitor_id,
                        baseline_run_id=baseline_run_id,
                        update_run_id=update_run_id,
                        event_type="new_paper",
                        paper_key=paper.key,
                        paper_title=paper.title,
                        old_value=None,
                        new_value=paper.doi or paper.title,
                        importance="review",
                        detail_json=json.dumps({"year": paper.year, "source": paper.source, "score": paper.score}),
                        manifest_path=manifest_path,
                        created_at=datetime.now(UTC).isoformat(),
                    )
                )
            for paper in removed:
                session.add(
                    UpdateEvent(
                        event_id=f"upd_{uuid4().hex}",
                        monitor_id=monitor_id,
                        baseline_run_id=baseline_run_id,
                        update_run_id=update_run_id,
                        event_type="not_seen_in_update",
                        paper_key=paper.key,
                        paper_title=paper.title,
                        old_value=paper.doi or paper.title,
                        new_value=None,
                        importance="low",
                        detail_json=json.dumps({"year": paper.year, "source": paper.source, "score": paper.score}),
                        manifest_path=manifest_path,
                        created_at=datetime.now(UTC).isoformat(),
                    )
                )
            session.add(
                UpdateEvent(
                    event_id=f"upd_{uuid4().hex}",
                    monitor_id=monitor_id,
                    baseline_run_id=baseline_run_id,
                    update_run_id=update_run_id,
                    event_type="summary",
                    paper_key=None,
                    paper_title=None,
                    old_value=None,
                    new_value=f"new={len(new)};removed={len(removed)};unchanged={unchanged_count}",
                    importance="info",
                    detail_json=None,
                    manifest_path=manifest_path,
                    created_at=datetime.now(UTC).isoformat(),
                )
            )

    def _update_monitor_last_run(self, monitor_id: str, update_run_id: str) -> None:
        with session_scope(self.settings) as session:
            monitor = session.scalar(select(TopicMonitor).where(TopicMonitor.monitor_id == monitor_id))
            if monitor:
                monitor.last_run_id = update_run_id
                monitor.updated_at = datetime.now(UTC).isoformat()

    def _warn(self, run_id: str, message: str) -> None:
        with session_scope(self.settings) as session:
            session.add(
                ErrorWarning(
                    event_id=f"err_{uuid4().hex}",
                    run_id=run_id,
                    module="monitor",
                    severity="warning",
                    paper_id=None,
                    message=message,
                    detail=None,
                    created_at=datetime.now(UTC).isoformat(),
                )
            )
