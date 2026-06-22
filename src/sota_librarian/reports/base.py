"""Placeholder report interfaces for Stage 5/6."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ReportResult:
    run_id: str
    files: list[Path] = field(default_factory=list)


class ReportGenerator:
    """Later stages will generate ranked papers, access queues, SOTA briefs, and exports."""

    def generate(self, run_id: str) -> ReportResult:
        raise NotImplementedError("Report generation is implemented in later stages.")
