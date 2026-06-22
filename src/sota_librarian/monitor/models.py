"""Lightweight dataclasses for Stage 7 monitoring/update workflow."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class PaperFingerprint:
    """Stable comparison key for candidate/ranked paper records."""

    key: str
    title: str
    doi: str | None = None
    year: int | None = None
    source: str | None = None
    score: float | None = None


@dataclass(slots=True)
class MonitorCreationResult:
    monitor_id: str
    topic: str
    baseline_run_id: str
    cadence: str
    manifest_path: str


@dataclass(slots=True)
class UpdateResult:
    monitor_id: str | None
    baseline_run_id: str
    update_run_id: str | None
    topic: str
    new_count: int
    removed_count: int
    unchanged_count: int
    changed_report_path: str
    manifest_path: str
