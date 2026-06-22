"""Change detection utilities for living-SOTA monitoring.

The Stage 7 diff is intentionally conservative: it compares normalised DOI/title
fingerprints from run outputs. Later stages can add citation/version/OA-delta
logic, but this gives a reproducible and testable monitoring foundation.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

from sota_librarian.monitor.models import PaperFingerprint


def load_paper_fingerprints(run_dir: Path) -> list[PaperFingerprint]:
    """Load comparable papers from the best available run output.

    Preference order:
    1. ranked_papers.csv, when Stage 2 has run;
    2. candidate_papers.csv, when only Stage 1 discovery exists.
    """

    ranked = run_dir / "ranked_papers.csv"
    candidates = run_dir / "candidate_papers.csv"
    if ranked.exists():
        return _load_csv(ranked, title_fields=["title", "canonical_title"], score_field="total_score")
    if candidates.exists():
        return _load_csv(candidates, title_fields=["title"], score_field=None)
    return []


def diff_fingerprints(
    baseline: list[PaperFingerprint], update: list[PaperFingerprint]
) -> tuple[list[PaperFingerprint], list[PaperFingerprint], list[PaperFingerprint]]:
    baseline_by_key = {paper.key: paper for paper in baseline if paper.key}
    update_by_key = {paper.key: paper for paper in update if paper.key}
    new = [paper for key, paper in update_by_key.items() if key not in baseline_by_key]
    removed = [paper for key, paper in baseline_by_key.items() if key not in update_by_key]
    unchanged = [paper for key, paper in update_by_key.items() if key in baseline_by_key]
    return sorted(new, key=lambda p: p.title), sorted(removed, key=lambda p: p.title), sorted(unchanged, key=lambda p: p.title)


def _load_csv(path: Path, title_fields: list[str], score_field: str | None) -> list[PaperFingerprint]:
    rows: list[PaperFingerprint] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            title = ""
            for field in title_fields:
                title = row.get(field) or ""
                if title:
                    break
            doi = _clean_doi(row.get("doi"))
            key = doi or _normalise_title_key(title)
            if not key:
                continue
            rows.append(
                PaperFingerprint(
                    key=key,
                    title=title or "Untitled paper",
                    doi=doi,
                    year=_int_or_none(row.get("year")),
                    source=row.get("source") or None,
                    score=_float_or_none(row.get(score_field)) if score_field else None,
                )
            )
    # Dedupe within a single output file.
    deduped: dict[str, PaperFingerprint] = {}
    for row in rows:
        deduped.setdefault(row.key, row)
    return list(deduped.values())


def _clean_doi(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip().lower()
    value = re.sub(r"^https?://(dx\.)?doi\.org/", "", value)
    return value or None


def _normalise_title_key(title: str | None) -> str:
    text = re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()
    return f"title:{text}" if text else ""


def _int_or_none(value: str | None) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except ValueError:
        return None


def _float_or_none(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None
