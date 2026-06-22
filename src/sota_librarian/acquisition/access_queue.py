"""Organisational access queue exports for important unavailable papers."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass, asdict
from pathlib import Path


@dataclass(slots=True)
class AccessQueueItem:
    priority: str
    paper_id: str
    title: str
    authors: str | None
    year: int | str | None
    venue: str | None
    doi: str | None
    publisher_url: str | None
    semantic_scholar_id: str | None
    openalex_id: str | None
    arxiv_id: str | None
    pmid: str | None
    pmcid: str | None
    abstract: str | None
    citation_count: str | int | None
    paper_role: str | None
    ranking_score: float | str | None
    reason_important: str
    access_attempts: list[str]
    suggested_route: str
    status: str = "pending"

    @property
    def full_citation(self) -> str:
        year = f" ({self.year})" if self.year else ""
        venue = f". {self.venue}" if self.venue else ""
        doi = f" doi:{self.doi}" if self.doi else ""
        authors = self.authors or "Unknown authors"
        return f"{authors}{year}. {self.title}{venue}.{doi}".strip()


def export_access_queue(run_dir: Path, items: list[AccessQueueItem]) -> dict[str, str]:
    critical_csv = run_dir / "critical_missing_papers.csv"
    queue_md = run_dir / "organisational_access_queue.md"
    bib_path = run_dir / "library_request_batch.bib"
    upload_template = run_dir / "manual_upload_manifest_template.csv"

    _write_critical_csv(critical_csv, items)
    _write_queue_md(queue_md, items)
    _write_bibtex(bib_path, items)
    _write_upload_template(upload_template, items)

    return {
        "critical_missing_papers": str(critical_csv),
        "organisational_access_queue": str(queue_md),
        "library_request_batch": str(bib_path),
        "manual_upload_manifest_template": str(upload_template),
    }


def _write_critical_csv(path: Path, items: list[AccessQueueItem]) -> None:
    fieldnames = [
        "priority",
        "paper_id",
        "title",
        "authors",
        "year",
        "venue",
        "doi",
        "publisher_url",
        "semantic_scholar_id",
        "openalex_id",
        "arxiv_id",
        "pmid",
        "pmcid",
        "abstract",
        "citation_count",
        "paper_role",
        "ranking_score",
        "reason_important",
        "access_attempts",
        "suggested_route",
        "status",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for item in items:
            row = asdict(item)
            row["access_attempts"] = json.dumps(item.access_attempts, ensure_ascii=False)
            writer.writerow(row)


def _write_queue_md(path: Path, items: list[AccessQueueItem]) -> None:
    lines = [
        "# Organisational Access Queue",
        "",
        "These papers were ranked as important but no automatically downloadable legal PDF was found.",
        "Use your university/organisation/library access, inter-library loan, author contact, or manual upload workflow.",
        "",
    ]
    if not items:
        lines.append("No important missing papers were queued in this run.")
    for idx, item in enumerate(items, start=1):
        lines.extend(
            [
                f"## {idx}. [{item.priority}] {item.title}",
                "",
                f"- **Paper ID:** `{item.paper_id}`",
                f"- **Citation:** {item.full_citation}",
                f"- **Role:** {item.paper_role or 'unknown'}",
                f"- **Ranking score:** {item.ranking_score}",
                f"- **DOI:** {item.doi or 'not available'}",
                f"- **Publisher URL:** {item.publisher_url or 'not available'}",
                f"- **Semantic Scholar ID:** {item.semantic_scholar_id or 'not available'}",
                f"- **OpenAlex ID:** {item.openalex_id or 'not available'}",
                f"- **arXiv ID:** {item.arxiv_id or 'not available'}",
                f"- **PMID/PMCID:** {item.pmid or 'not available'} / {item.pmcid or 'not available'}",
                f"- **Why important:** {item.reason_important}",
                f"- **Access attempts:** {', '.join(item.access_attempts) if item.access_attempts else 'none recorded'}",
                f"- **Suggested route:** {item.suggested_route}",
                "",
            ]
        )
        if item.abstract:
            lines.extend(["**Abstract**", "", item.abstract, ""])
    path.write_text("\n".join(lines), encoding="utf-8")


def _write_bibtex(path: Path, items: list[AccessQueueItem]) -> None:
    entries = []
    for item in items:
        key = _bibtex_key(item)
        fields = {
            "title": item.title,
            "author": (item.authors or "").replace(";", " and"),
            "year": str(item.year or ""),
            "journal": item.venue or "",
            "doi": item.doi or "",
            "url": item.publisher_url or "",
            "note": f"SOTA Librarian access queue priority: {item.priority}",
        }
        body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
        entries.append(f"@article{{{key},\n{body}\n}}")
    path.write_text("\n\n".join(entries) + ("\n" if entries else ""), encoding="utf-8")


def _write_upload_template(path: Path, items: list[AccessQueueItem]) -> None:
    fieldnames = ["paper_id", "doi", "title", "expected_filename", "local_pdf_path", "notes"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for item in items:
            writer.writerow(
                {
                    "paper_id": item.paper_id,
                    "doi": item.doi or "",
                    "title": item.title,
                    "expected_filename": f"{item.paper_id}.pdf",
                    "local_pdf_path": "",
                    "notes": "Fill local_pdf_path after obtaining the paper through authorised organisational access.",
                }
            )


def _bibtex_key(item: AccessQueueItem) -> str:
    first_author = "unknown"
    if item.authors:
        first_author = item.authors.split(";")[0].strip().split(" ")[-1].lower()
    year = item.year or "nd"
    title_token = "paper"
    if item.title:
        title_token = "".join(ch.lower() for ch in item.title.split()[0] if ch.isalnum()) or "paper"
    return f"{first_author}{year}{title_token}"
