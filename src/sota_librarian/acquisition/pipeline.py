"""Stage 3 legal PDF acquisition and organisational access queue pipeline."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import delete, select

from sota_librarian.acquisition.access_queue import AccessQueueItem, export_access_queue
from sota_librarian.acquisition.downloader import PDFDownloader, PDFDownloadError
from sota_librarian.acquisition.source_validation import classify_pdf_source
from sota_librarian.config import Settings
from sota_librarian.db.models import (
    ErrorWarning,
    LegalAccessStatus,
    OrganisationalAccessRequest,
    PDFRecord,
    SearchRun,
    utc_now_iso,
)
from sota_librarian.db.session import init_db, session_scope


@dataclass(slots=True)
class AcquisitionPaper:
    paper_id: str
    title: str
    authors: str | None = None
    year: int | None = None
    venue: str | None = None
    abstract: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    semantic_scholar_id: str | None = None
    openalex_id: str | None = None
    crossref_id: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    publisher_url: str | None = None
    best_pdf_url: str | None = None
    citation_count: int | None = None
    is_open_access: bool | None = None
    oa_status: str | None = None
    license: str | None = None
    sources: str | None = None
    role: str | None = None
    quality_tier: str | None = None
    quality_score: float | None = None
    total_score: float | None = None
    score_explanation: str | None = None


@dataclass(slots=True)
class AcquisitionOutcome:
    paper_id: str
    title: str
    action: str
    status: str
    source_url: str | None
    source_type: str | None
    legal_basis: str | None
    licence: str | None
    local_path: str | None
    sha256: str | None
    file_size_bytes: int | None
    ranking_score: float | None
    reason: str


class AcquisitionPipeline:
    """Download lawful PDFs for Tier A/B papers and queue the rest."""

    def __init__(self, settings: Settings, downloader: PDFDownloader | None = None) -> None:
        self.settings = settings
        self.downloader = downloader or PDFDownloader(settings)

    def acquire(self, run_id: str | None = None) -> dict:
        init_db(self.settings)
        run = self._resolve_run(run_id)
        run_dir = self.settings.app.run_dir / run.run_id
        ranked_path = run_dir / "ranked_papers.csv"
        canonical_path = run_dir / "canonical_papers.csv"
        if not ranked_path.exists():
            raise FileNotFoundError(f"Stage 2 ranked file not found: {ranked_path}. Run 'sota rank' first.")
        if not canonical_path.exists():
            raise FileNotFoundError(f"Stage 2 canonical file not found: {canonical_path}. Run 'sota rank' first.")

        canonical_by_id = _read_csv_by_id(canonical_path)
        ranked_rows = _read_csv_rows(ranked_path)
        papers = [_paper_from_rows(row, canonical_by_id.get(row["paper_id"], {})) for row in ranked_rows]

        outcomes: list[AcquisitionOutcome] = []
        queue_items: list[AccessQueueItem] = []
        failed_rows: list[dict] = []
        download_count = 0
        max_downloads = self.settings.acquisition.max_downloads_per_run

        for paper in papers:
            if paper.quality_tier not in set(self.settings.acquisition.download_tiers):
                outcomes.append(
                    AcquisitionOutcome(
                        paper_id=paper.paper_id,
                        title=paper.title,
                        action="metadata_only",
                        status="skipped",
                        source_url=paper.best_pdf_url,
                        source_type=None,
                        legal_basis=None,
                        licence=paper.license,
                        local_path=None,
                        sha256=None,
                        file_size_bytes=None,
                        ranking_score=paper.total_score,
                        reason=f"Tier {paper.quality_tier} is not configured for automatic download.",
                    )
                )
                continue

            validation = classify_pdf_source(
                paper.best_pdf_url,
                arxiv_id=paper.arxiv_id,
                is_open_access=paper.is_open_access,
                oa_status=paper.oa_status,
                allowed_legal_sources=self.settings.legal.allowed_legal_sources,
                disallowed_sources=self.settings.legal.disallowed_sources,
            )
            if not self.settings.legal.allow_automatic_download:
                validation = type(validation)(False, validation.legal_basis, validation.source_type, "Automatic download is disabled by configuration.")

            if validation.allowed and paper.best_pdf_url and download_count < max_downloads:
                try:
                    outcome = self._download_paper(run.run_id, run_dir, paper, validation)
                    outcomes.append(outcome)
                    download_count += 1
                    continue
                except Exception as exc:  # noqa: BLE001 - log and queue instead of crashing the run.
                    failed = {
                        "paper_id": paper.paper_id,
                        "title": paper.title,
                        "url": paper.best_pdf_url,
                        "error_type": type(exc).__name__,
                        "error": str(exc),
                        "recorded_at": datetime.now(UTC).isoformat(),
                    }
                    failed_rows.append(failed)
                    self._persist_error(run.run_id, paper.paper_id, "PDF download failed", failed)
                    outcomes.append(
                        AcquisitionOutcome(
                            paper_id=paper.paper_id,
                            title=paper.title,
                            action="queue",
                            status="download_failed_queued",
                            source_url=paper.best_pdf_url,
                            source_type=validation.source_type,
                            legal_basis=validation.legal_basis,
                            licence=paper.license,
                            local_path=None,
                            sha256=None,
                            file_size_bytes=None,
                            ranking_score=paper.total_score,
                            reason=f"Legal source candidate failed to download: {exc}",
                        )
                    )
                    queue_items.append(_queue_item(paper, f"Legal source candidate failed to download: {exc}"))
                    continue

            if validation.allowed and download_count >= max_downloads:
                reason = f"Configured max downloads per run reached ({max_downloads}); queue for later acquisition."
            else:
                reason = validation.reason

            outcomes.append(
                AcquisitionOutcome(
                    paper_id=paper.paper_id,
                    title=paper.title,
                    action="queue",
                    status="queued",
                    source_url=paper.best_pdf_url,
                    source_type=validation.source_type,
                    legal_basis=validation.legal_basis,
                    licence=paper.license,
                    local_path=None,
                    sha256=None,
                    file_size_bytes=None,
                    ranking_score=paper.total_score,
                    reason=reason,
                )
            )
            queue_items.append(_queue_item(paper, reason))

        outputs = self._write_outputs(run_dir, outcomes, queue_items, failed_rows)
        self._persist(run.run_id, outcomes, queue_items)
        manifest = {
            "run_id": run.run_id,
            "topic": run.topic,
            "stage": "stage3_legal_acquisition_access_queue",
            "created_at": datetime.now(UTC).isoformat(),
            "ranked_papers_considered": len(papers),
            "downloaded_count": sum(1 for o in outcomes if o.status == "downloaded"),
            "queued_count": len(queue_items),
            "metadata_only_count": sum(1 for o in outcomes if o.action == "metadata_only"),
            "failed_download_count": len(failed_rows),
            "outputs": outputs,
        }
        (run_dir / "stage3_acquisition_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with session_scope(self.settings) as session:
            db_run = session.scalar(select(SearchRun).where(SearchRun.run_id == run.run_id))
            if db_run:
                db_run.status = "acquired_stage3"
                db_run.completed_at = datetime.now(UTC).isoformat()
        return manifest

    def _resolve_run(self, run_id: str | None) -> SearchRun:
        with session_scope(self.settings) as session:
            if run_id and run_id != "latest":
                run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            else:
                run = session.scalar(
                    select(SearchRun)
                    .where(SearchRun.status.in_(["ranked_stage2", "acquired_stage3"]))
                    .order_by(SearchRun.created_at.desc())
                )
            if not run:
                raise FileNotFoundError("No Stage 2 ranked run found. Run 'sota rank' first.")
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

    def _download_paper(self, run_id: str, run_dir: Path, paper: AcquisitionPaper, validation) -> AcquisitionOutcome:
        if not paper.best_pdf_url:
            raise PDFDownloadError("No PDF URL available.")
        downloaded = self.downloader.download(paper.best_pdf_url)
        ext = ".pdf"
        file_name = f"{_safe_filename(paper.paper_id)}{ext}"
        path = self.settings.app.data_dir / "library" / "papers" / paper.paper_id / file_name
        self.downloader.save(downloaded, path)
        return AcquisitionOutcome(
            paper_id=paper.paper_id,
            title=paper.title,
            action="download",
            status="downloaded",
            source_url=downloaded.final_url,
            source_type=validation.source_type,
            legal_basis=validation.legal_basis,
            licence=paper.license,
            local_path=str(path),
            sha256=downloaded.sha256,
            file_size_bytes=downloaded.file_size_bytes,
            ranking_score=paper.total_score,
            reason=f"Downloaded from allowed legal source: {validation.reason}",
        )

    def _write_outputs(
        self,
        run_dir: Path,
        outcomes: list[AcquisitionOutcome],
        queue_items: list[AccessQueueItem],
        failed_rows: list[dict],
    ) -> dict[str, str]:
        download_manifest = run_dir / "legal_download_manifest.json"
        failed_log = run_dir / "failed_access_log.csv"
        download_manifest.write_text(
            json.dumps([asdict(o) for o in outcomes], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _write_failed_log(failed_log, failed_rows)
        queue_outputs = export_access_queue(run_dir, queue_items)
        outputs = {
            "legal_download_manifest": str(download_manifest),
            "failed_access_log": str(failed_log),
            **queue_outputs,
        }
        return outputs

    def _persist(
        self,
        run_id: str,
        outcomes: list[AcquisitionOutcome],
        queue_items: list[AccessQueueItem],
    ) -> None:
        with session_scope(self.settings) as session:
            session.execute(delete(LegalAccessStatus).where(LegalAccessStatus.paper_id.in_([o.paper_id for o in outcomes])))
            session.execute(delete(OrganisationalAccessRequest).where(OrganisationalAccessRequest.run_id == run_id))

            for outcome in outcomes:
                session.add(
                    LegalAccessStatus(
                        access_id=_new_id("access"),
                        paper_id=outcome.paper_id,
                        oa_status=None,
                        legal_basis=outcome.legal_basis,
                        best_pdf_url=outcome.source_url,
                        licence=outcome.licence,
                        source=outcome.source_type,
                        decision=outcome.action,
                        decision_reason=outcome.reason,
                        checked_at=utc_now_iso(),
                    )
                )
                if outcome.status == "downloaded" and outcome.local_path and outcome.sha256:
                    existing = session.scalar(select(PDFRecord).where(PDFRecord.sha256 == outcome.sha256))
                    if not existing:
                        session.add(
                            PDFRecord(
                                pdf_id=_new_id("pdf"),
                                paper_id=outcome.paper_id,
                                local_path=outcome.local_path,
                                source_url=outcome.source_url,
                                source_type=outcome.source_type,
                                legal_basis=outcome.legal_basis,
                                licence=outcome.licence,
                                sha256=outcome.sha256,
                                file_size_bytes=outcome.file_size_bytes,
                                downloaded_at=utc_now_iso(),
                                user_provided=0,
                                non_redistributable=0,
                            )
                        )

            for item in queue_items:
                session.add(
                    OrganisationalAccessRequest(
                        request_id=_new_id("accessreq"),
                        run_id=run_id,
                        paper_id=item.paper_id,
                        priority=item.priority,
                        full_citation=item.full_citation,
                        title=item.title,
                        authors=item.authors,
                        year=_to_int(item.year),
                        venue=item.venue,
                        doi=item.doi,
                        publisher_url=item.publisher_url,
                        semantic_scholar_id=item.semantic_scholar_id,
                        openalex_id=item.openalex_id,
                        arxiv_id=item.arxiv_id,
                        pmid=item.pmid,
                        pmcid=item.pmcid,
                        abstract=item.abstract,
                        citation_counts_json=json.dumps({"max_citation_count": item.citation_count}),
                        paper_role=item.paper_role,
                        ranking_score=_to_float(item.ranking_score),
                        reason_important=item.reason_important,
                        access_attempts_json=json.dumps(item.access_attempts, ensure_ascii=False),
                        suggested_route=item.suggested_route,
                        status=item.status,
                    )
                )

    def _persist_error(self, run_id: str, paper_id: str, message: str, detail: dict) -> None:
        with session_scope(self.settings) as session:
            session.add(
                ErrorWarning(
                    event_id=_new_id("err"),
                    run_id=run_id,
                    module="acquisition",
                    severity="warning",
                    paper_id=paper_id,
                    message=message,
                    detail=json.dumps(detail, ensure_ascii=False),
                )
            )


def _read_csv_rows(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _read_csv_by_id(path: Path) -> dict[str, dict]:
    return {row["paper_id"]: row for row in _read_csv_rows(path)}


def _paper_from_rows(ranked: dict, canonical: dict) -> AcquisitionPaper:
    return AcquisitionPaper(
        paper_id=ranked.get("paper_id") or canonical.get("paper_id"),
        title=ranked.get("title") or canonical.get("canonical_title") or "Untitled paper",
        authors=ranked.get("authors") or canonical.get("authors"),
        year=_to_int(ranked.get("year") or canonical.get("year")),
        venue=ranked.get("venue") or canonical.get("venue"),
        abstract=canonical.get("abstract"),
        doi=ranked.get("doi") or canonical.get("doi"),
        arxiv_id=ranked.get("arxiv_id") or canonical.get("arxiv_id"),
        semantic_scholar_id=ranked.get("semantic_scholar_id") or canonical.get("semantic_scholar_id"),
        openalex_id=ranked.get("openalex_id") or canonical.get("openalex_id"),
        crossref_id=canonical.get("crossref_id"),
        pmid=canonical.get("pmid"),
        pmcid=canonical.get("pmcid"),
        publisher_url=_publisher_url(canonical),
        best_pdf_url=canonical.get("best_pdf_url"),
        citation_count=_to_int(canonical.get("citation_count")),
        is_open_access=_to_bool(canonical.get("is_open_access")),
        oa_status=canonical.get("oa_status"),
        license=canonical.get("license"),
        sources=canonical.get("sources"),
        role=ranked.get("role"),
        quality_tier=ranked.get("quality_tier"),
        quality_score=_to_float(ranked.get("quality_score")),
        total_score=_to_float(ranked.get("total_score")),
        score_explanation=ranked.get("score_explanation"),
    )


def _publisher_url(canonical: dict) -> str | None:
    doi = canonical.get("doi")
    if doi:
        return f"https://doi.org/{doi}"
    arxiv_id = canonical.get("arxiv_id")
    if arxiv_id:
        return f"https://arxiv.org/abs/{arxiv_id}"
    return None


def _queue_item(paper: AcquisitionPaper, reason: str) -> AccessQueueItem:
    return AccessQueueItem(
        priority=_priority(paper),
        paper_id=paper.paper_id,
        title=paper.title,
        authors=paper.authors,
        year=paper.year,
        venue=paper.venue,
        doi=paper.doi,
        publisher_url=paper.publisher_url,
        semantic_scholar_id=paper.semantic_scholar_id,
        openalex_id=paper.openalex_id,
        arxiv_id=paper.arxiv_id,
        pmid=paper.pmid,
        pmcid=paper.pmcid,
        abstract=paper.abstract,
        citation_count=paper.citation_count,
        paper_role=paper.role,
        ranking_score=paper.total_score,
        reason_important=_importance_reason(paper, reason),
        access_attempts=[reason],
        suggested_route=_suggested_route(paper),
        status="pending",
    )


def _priority(paper: AcquisitionPaper) -> str:
    score = paper.total_score or 0.0
    if paper.quality_tier == "A" and score >= 0.70:
        return "Critical"
    if paper.quality_tier == "A":
        return "High"
    if score >= 0.60:
        return "High"
    return "Medium"


def _importance_reason(paper: AcquisitionPaper, access_reason: str) -> str:
    pieces = [f"Tier {paper.quality_tier} paper", f"role={paper.role}", f"score={paper.total_score}"]
    if paper.score_explanation:
        pieces.append(paper.score_explanation)
    pieces.append(f"access reason: {access_reason}")
    return "; ".join(str(p) for p in pieces if p)


def _suggested_route(paper: AcquisitionPaper) -> str:
    if paper.doi:
        return "Use university/library DOI lookup; if unavailable, request via inter-library loan or contact author."
    if paper.arxiv_id:
        return "Check arXiv/version history manually; upload authorised PDF if obtained."
    return "Search institutional library, publisher landing page, author webpage, or contact author; upload authorised PDF manually."


def _write_failed_log(path: Path, rows: list[dict]) -> None:
    fieldnames = ["paper_id", "title", "url", "error_type", "error", "recorded_at"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fieldnames})


def _safe_filename(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_") or uuid4().hex


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _to_int(value) -> int | None:
    if value in (None, "", "None"):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _to_float(value) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_bool(value) -> bool | None:
    if value in (None, "", "None"):
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    return None
