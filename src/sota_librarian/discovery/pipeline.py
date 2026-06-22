"""Stage 1 scholarly discovery pipeline.

This module deliberately stops before deduplication, ranking, legal acquisition,
PDF parsing, indexing, or RAG. It produces auditable candidate metadata and raw
source responses for Stage 2+.
"""

from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from sota_librarian.config import Settings
from sota_librarian.db.models import ErrorWarning, RawSourceResult, SearchRun, SourceQuery as SourceQueryModel
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.http.client import ScholarlyHTTPClient
from sota_librarian.sources.base import NormalisedCandidate, RawSourceRecord, SourceAdapter, SourceQuery
from sota_librarian.sources.registry import create_adapter, validate_sources


CANDIDATE_COLUMNS = [
    "title",
    "source",
    "abstract",
    "authors",
    "year",
    "publication_date",
    "venue",
    "doi",
    "arxiv_id",
    "semantic_scholar_id",
    "openalex_id",
    "crossref_id",
    "pmid",
    "pmcid",
    "landing_url",
    "pdf_url",
    "citation_count",
    "reference_count",
    "is_open_access",
    "oa_status",
    "best_oa_pdf_url",
    "license",
    "raw_result_id",
]


class DiscoveryService:
    def __init__(self, settings: Settings, http: ScholarlyHTTPClient | None = None) -> None:
        self.settings = settings
        self.http = http or ScholarlyHTTPClient(settings)

    def discover(self, topic: str, source_names: list[str], max_results: int | None = None) -> dict:
        init_db(self.settings)
        source_names = validate_sources(source_names)
        max_results = max_results or self.settings.sources.max_results_per_source
        run_id = _new_run_id("discover")
        run_dir = self.settings.app.run_dir / run_id
        raw_dir = run_dir / "raw_results"
        raw_dir.mkdir(parents=True, exist_ok=True)

        with session_scope(self.settings) as session:
            session.add(
                SearchRun(
                    run_id=run_id,
                    topic=topic,
                    profile=self.settings.ranking.default_profile,
                    config_hash=_config_hash(self.settings),
                    status="discovery_started",
                    source_set=",".join(source_names),
                    notes="Stage 1 discovery MVP: metadata discovery only; no PDF download and no RAG.",
                )
            )

        adapters = {name: create_adapter(name, self.http, self.settings) for name in source_names}
        candidates: list[NormalisedCandidate] = []
        source_manifest: dict[str, dict] = {}
        discovered_dois: set[str] = set()

        for name, adapter in adapters.items():
            if not adapter.supports_topic_search:
                continue
            adapter_candidates, doi_set, source_summary = self._run_topic_adapter(
                session_settings=self.settings,
                run_id=run_id,
                run_dir=run_dir,
                raw_dir=raw_dir,
                adapter=adapter,
                topic=topic,
                max_results=max_results,
            )
            candidates.extend(adapter_candidates)
            discovered_dois.update(doi_set)
            source_manifest[name] = source_summary

        if "unpaywall" in adapters and discovered_dois:
            enrichment_summary, enrichment_by_doi = self._run_unpaywall_enrichment(
                run_id=run_id,
                run_dir=run_dir,
                raw_dir=raw_dir,
                adapter=adapters["unpaywall"],
                dois=sorted(discovered_dois),
                max_results=max_results,
            )
            source_manifest["unpaywall"] = enrichment_summary
            candidates = _merge_unpaywall_enrichment(candidates, enrichment_by_doi)
        elif "unpaywall" in adapters:
            source_manifest["unpaywall"] = {
                "source": "unpaywall",
                "status": "skipped_no_dois",
                "queries": 0,
                "raw_records": 0,
                "normalised_candidates": 0,
            }

        _write_candidates_csv(run_dir / "candidate_papers.csv", candidates)
        manifest = {
            "run_id": run_id,
            "topic": topic,
            "created_at": datetime.now(UTC).isoformat(),
            "stage": "stage1_discovery_mvp",
            "sources_requested": source_names,
            "max_results_per_source": max_results,
            "source_manifest": source_manifest,
            "candidate_count": len(candidates),
            "outputs": {
                "raw_results_dir": str(raw_dir),
                "source_manifest": str(run_dir / "source_manifest.json"),
                "candidate_papers": str(run_dir / "candidate_papers.csv"),
            },
        }
        (run_dir / "source_manifest.json").write_text(
            json.dumps(source_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (run_dir / "run_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        with session_scope(self.settings) as session:
            run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            if run:
                run.status = "discovery_completed"
                run.completed_at = datetime.now(UTC).isoformat()

        return manifest

    def _run_topic_adapter(
        self,
        session_settings: Settings,
        run_id: str,
        run_dir: Path,
        raw_dir: Path,
        adapter: SourceAdapter,
        topic: str,
        max_results: int,
    ) -> tuple[list[NormalisedCandidate], set[str], dict]:
        queries = adapter.build_queries(topic, max_results)
        all_candidates: list[NormalisedCandidate] = []
        doi_set: set[str] = set()
        raw_count = 0

        for query in queries:
            source_query_id = _new_id("sq")
            with session_scope(session_settings) as session:
                session.add(
                    SourceQueryModel(
                        source_query_id=source_query_id,
                        run_id=run_id,
                        source=adapter.name,
                        query_text=query.query_text,
                        query_type=query.query_type,
                        facet=query.facet,
                        executed_at=datetime.now(UTC).isoformat(),
                        status="started",
                        result_count=0,
                    )
                )

            try:
                raw_records = adapter.search(query)
            except Exception as exc:  # noqa: BLE001 - source failures must not crash the whole run.
                _mark_source_query_failed(session_settings, run_id, source_query_id, adapter.name, exc)
                failure_payload = {
                    "source": adapter.name,
                    "query": query.query_text,
                    "status": "failed",
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "recorded_at": datetime.now(UTC).isoformat(),
                }
                (raw_dir / f"{adapter.name}_{source_query_id}_failed.json").write_text(
                    json.dumps(failure_payload, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                continue

            raw_count += len(raw_records)
            raw_file = raw_dir / f"{adapter.name}_{source_query_id}.json"
            raw_file.write_text(
                json.dumps([r.raw for r in raw_records], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            with session_scope(session_settings) as session:
                for raw in raw_records:
                    raw_result_id = _new_id("raw")
                    session.add(_raw_model(raw_result_id, run_id, source_query_id, raw))
                    candidate = adapter.normalise(raw)
                    candidate = _with_raw_id(candidate, raw_result_id)
                    all_candidates.append(candidate)
                    if candidate.doi:
                        doi_set.add(candidate.doi)
                sq = session.scalar(
                    select(SourceQueryModel).where(SourceQueryModel.source_query_id == source_query_id)
                )
                if sq:
                    sq.status = "completed"
                    sq.result_count = len(raw_records)

        failed_queries = 0
        with session_scope(session_settings) as session:
            for query_model in session.scalars(
                select(SourceQueryModel).where(
                    SourceQueryModel.run_id == run_id,
                    SourceQueryModel.source == adapter.name,
                )
            ):
                if query_model.status == "failed":
                    failed_queries += 1

        status = "completed" if failed_queries == 0 else "partial_failed"
        if failed_queries == len(queries):
            status = "failed"

        return all_candidates, doi_set, {
            "source": adapter.name,
            "status": status,
            "queries": len(queries),
            "failed_queries": failed_queries,
            "raw_records": raw_count,
            "normalised_candidates": len(all_candidates),
        }

    def _run_unpaywall_enrichment(
        self,
        run_id: str,
        run_dir: Path,
        raw_dir: Path,
        adapter: SourceAdapter,
        dois: list[str],
        max_results: int,
    ) -> tuple[dict, dict[str, NormalisedCandidate]]:
        enrichment_by_doi: dict[str, NormalisedCandidate] = {}
        selected = dois[: max_results]
        source_query_id = _new_id("sq")
        with session_scope(self.settings) as session:
            session.add(
                SourceQueryModel(
                    source_query_id=source_query_id,
                    run_id=run_id,
                    source="unpaywall",
                    query_text=",".join(selected),
                    query_type="doi_enrichment_batch",
                    facet="open_access_lookup",
                    executed_at=datetime.now(UTC).isoformat(),
                    status="started",
                    result_count=0,
                )
            )

        raw_payloads = []
        failed_lookups = 0
        for doi in selected:
            try:
                raw = adapter.lookup_doi(doi)
            except Exception as exc:  # noqa: BLE001 - DOI enrichment should degrade gracefully.
                failed_lookups += 1
                _record_error(
                    self.settings,
                    run_id=run_id,
                    module="discovery.unpaywall",
                    severity="warning",
                    message=f"Unpaywall DOI lookup failed for {doi}",
                    detail=f"{type(exc).__name__}: {exc}",
                )
                continue
            if raw is None:
                continue
            raw_payloads.append(raw.raw)
            with session_scope(self.settings) as session:
                raw_result_id = _new_id("raw")
                session.add(_raw_model(raw_result_id, run_id, source_query_id, raw))
                candidate = adapter.normalise(raw)
                candidate = _with_raw_id(candidate, raw_result_id)
                if candidate.doi:
                    enrichment_by_doi[candidate.doi] = candidate

        (raw_dir / f"unpaywall_{source_query_id}.json").write_text(
            json.dumps(raw_payloads, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with session_scope(self.settings) as session:
            sq = session.scalar(select(SourceQueryModel).where(SourceQueryModel.source_query_id == source_query_id))
            if sq:
                sq.status = "completed"
                sq.result_count = len(raw_payloads)

        status = "completed" if failed_lookups == 0 else "partial_failed"
        if selected and failed_lookups == len(selected):
            status = "failed"

        return (
            {
                "source": "unpaywall",
                "status": status,
                "queries": 1,
                "doi_lookups_requested": len(selected),
                "failed_lookups": failed_lookups,
                "raw_records": len(raw_payloads),
                "normalised_candidates": len(enrichment_by_doi),
            },
            enrichment_by_doi,
        )


def _mark_source_query_failed(
    settings: Settings, run_id: str, source_query_id: str, source: str, exc: Exception
) -> None:
    with session_scope(settings) as session:
        sq = session.scalar(select(SourceQueryModel).where(SourceQueryModel.source_query_id == source_query_id))
        if sq:
            sq.status = "failed"
            sq.result_count = 0
        session.add(
            ErrorWarning(
                event_id=_new_id("err"),
                run_id=run_id,
                module=f"discovery.{source}",
                severity="warning",
                message=f"Source {source} failed during discovery; continuing with remaining sources.",
                detail=f"{type(exc).__name__}: {exc}",
            )
        )


def _record_error(
    settings: Settings,
    run_id: str,
    module: str,
    severity: str,
    message: str,
    detail: str | None = None,
) -> None:
    with session_scope(settings) as session:
        session.add(
            ErrorWarning(
                event_id=_new_id("err"),
                run_id=run_id,
                module=module,
                severity=severity,
                message=message,
                detail=detail,
            )
        )


def _raw_model(
    raw_result_id: str,
    run_id: str,
    source_query_id: str,
    raw: RawSourceRecord,
) -> RawSourceResult:
    payload = json.dumps(raw.raw, ensure_ascii=False, sort_keys=True)
    return RawSourceResult(
        raw_result_id=raw_result_id,
        run_id=run_id,
        source_query_id=source_query_id,
        source=raw.source,
        source_record_id=raw.source_record_id,
        raw_payload=payload,
        payload_hash=hashlib.sha256(payload.encode("utf-8")).hexdigest(),
    )


def _with_raw_id(candidate: NormalisedCandidate, raw_result_id: str) -> NormalisedCandidate:
    data = asdict(candidate)
    data["raw_result_id"] = raw_result_id
    return NormalisedCandidate(**data)


def _merge_unpaywall_enrichment(
    candidates: list[NormalisedCandidate], enrichment_by_doi: dict[str, NormalisedCandidate]
) -> list[NormalisedCandidate]:
    merged: list[NormalisedCandidate] = []
    for candidate in candidates:
        if not candidate.doi or candidate.doi not in enrichment_by_doi:
            merged.append(candidate)
            continue
        enrichment = enrichment_by_doi[candidate.doi]
        data = asdict(candidate)
        data["is_open_access"] = enrichment.is_open_access
        data["oa_status"] = enrichment.oa_status
        data["best_oa_pdf_url"] = enrichment.best_oa_pdf_url
        data["license"] = enrichment.license
        # Do not overwrite source-specific PDF hints, but use Unpaywall as fallback.
        data["pdf_url"] = data.get("pdf_url") or enrichment.pdf_url
        merged.append(NormalisedCandidate(**data))
    return merged


def _write_candidates_csv(path: Path, candidates: list[NormalisedCandidate]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CANDIDATE_COLUMNS)
        writer.writeheader()
        for candidate in candidates:
            row = asdict(candidate)
            row["authors"] = "; ".join(candidate.authors)
            writer.writerow({col: row.get(col) for col in CANDIDATE_COLUMNS})


def _new_run_id(prefix: str) -> str:
    return f"run_{prefix}_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:8]}"


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _config_hash(settings: Settings) -> str:
    payload = settings.model_dump(mode="json")
    encoded = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]
