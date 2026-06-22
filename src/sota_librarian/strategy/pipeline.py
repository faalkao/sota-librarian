"""Stage 6 research-strategy reports and proposal evidence pack pipeline."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import desc, select

from sota_librarian.config import Settings
from sota_librarian.db.models import ErrorWarning, ResearchStrategyReport, SearchRun
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.strategy.collect import load_strategy_bundle, resolve_run
from sota_librarian.strategy.render import write_strategy_reports


@dataclass(slots=True)
class StrategyResult:
    run_id: str
    report_id: str
    topic: str
    output_dir: str
    output_count: int
    ranked_papers: int
    evidence_snippets: int
    access_queue_items: int
    manifest_path: str
    literature_brief_path: str
    proposal_pack_path: str


class StrategyPipeline:
    """Generate Stage 6 research-strategy reports from local evidence.

    Inputs are Stage 2 ranked papers, Stage 3 access/download manifests, and
    Stage 4 indexed chunks. This pipeline deliberately uses deterministic,
    evidence-grounded report generation rather than unsupported LLM synthesis.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def generate(self, run_id: str | None = "latest") -> StrategyResult:
        init_db(self.settings)
        run = resolve_run(self.settings, run_id)
        run_dir = self.settings.app.run_dir / run.run_id
        bundle = load_strategy_bundle(self.settings, run)
        outputs = write_strategy_reports(run_dir, bundle)
        report_id = f"strat_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:8]}"
        manifest_path = outputs["stage6_strategy_manifest"]
        self._persist(run.run_id, report_id, bundle, outputs, manifest_path)
        return StrategyResult(
            run_id=run.run_id,
            report_id=report_id,
            topic=run.topic,
            output_dir=str(run_dir / "strategy"),
            output_count=len(outputs),
            ranked_papers=len(bundle.ranked_papers),
            evidence_snippets=len(bundle.evidence_snippets),
            access_queue_items=bundle.access_queue_count,
            manifest_path=manifest_path,
            literature_brief_path=outputs["evidence_grounded_literature_brief"],
            proposal_pack_path=outputs["proposal_evidence_pack"],
        )

    def _persist(self, run_id: str, report_id: str, bundle, outputs: dict[str, str], manifest_path: str) -> None:
        with session_scope(self.settings) as session:
            session.add(
                ResearchStrategyReport(
                    report_id=report_id,
                    run_id=run_id,
                    topic=bundle.topic,
                    report_type="stage6_research_strategy_pack",
                    output_dir=str(self.settings.app.run_dir / run_id / "strategy"),
                    manifest_path=manifest_path,
                    outputs_json=json.dumps(outputs, ensure_ascii=False),
                    evidence_count=len(bundle.evidence_snippets),
                    created_at=datetime.now(UTC).isoformat(),
                )
            )
            run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            if run:
                run.status = "strategy_reported_stage6"
                run.completed_at = datetime.now(UTC).isoformat()
            if not bundle.evidence_snippets:
                session.add(
                    ErrorWarning(
                        event_id=f"err_{uuid4().hex}",
                        run_id=run_id,
                        module="strategy",
                        severity="warning",
                        paper_id=None,
                        message="Stage 6 generated reports without indexed evidence snippets.",
                        detail="Run 'sota parse' after adding PDFs to strengthen evidence-grounded sections.",
                    )
                )
