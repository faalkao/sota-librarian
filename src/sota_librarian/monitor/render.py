"""Render monitoring/update reports."""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

from sota_librarian.monitor.models import PaperFingerprint


def write_change_report(
    output_dir: Path,
    topic: str,
    baseline_run_id: str,
    update_run_id: str | None,
    new: list[PaperFingerprint],
    removed: list[PaperFingerprint],
    unchanged: list[PaperFingerprint],
) -> dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = output_dir / "new_papers.csv"
    md_path = output_dir / "what_changed.md"
    manifest_path = output_dir / "stage7_update_manifest.json"

    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["title", "doi", "year", "source", "score", "key"])
        writer.writeheader()
        for paper in new:
            writer.writerow(
                {
                    "title": paper.title,
                    "doi": paper.doi or "",
                    "year": paper.year or "",
                    "source": paper.source or "",
                    "score": paper.score if paper.score is not None else "",
                    "key": paper.key,
                }
            )

    lines = [
        "# What Changed?",
        "",
        f"**Topic:** {topic}",
        f"**Baseline run:** `{baseline_run_id}`",
        f"**Update run:** `{update_run_id or 'not executed / supplied output only'}`",
        "",
        "## Summary",
        "",
        f"- New papers detected: **{len(new)}**",
        f"- Papers no longer present in update output: **{len(removed)}**",
        f"- Unchanged papers: **{len(unchanged)}**",
        "",
        "## New papers",
        "",
    ]
    if new:
        for idx, paper in enumerate(new[:50], start=1):
            doi = f" DOI: `{paper.doi}`." if paper.doi else ""
            year = f" ({paper.year})" if paper.year else ""
            lines.append(f"{idx}. **{paper.title}**{year}.{doi}")
    else:
        lines.append("No new papers were detected by the current fingerprint comparison.")
    lines += [
        "",
        "## Recommended next actions",
        "",
        "1. Run `sota rank --run <update_run_id>` if this update created a new discovery run.",
        "2. Run `sota acquire --run <update_run_id>` to check for newly available legal PDFs.",
        "3. Review `new_papers.csv` before treating new papers as SOTA-critical.",
        "4. Keep the baseline run unchanged for reproducibility.",
        "",
        "## Boundary",
        "",
        "Stage 7 compares DOI/title fingerprints. It does not yet detect changed citation counts, arXiv version deltas, or newly published preprint versions unless they appear as distinct source records.",
    ]
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    manifest = {
        "stage": "stage7_monitor_update",
        "topic": topic,
        "baseline_run_id": baseline_run_id,
        "update_run_id": update_run_id,
        "created_at": datetime.now(UTC).isoformat(),
        "counts": {
            "new": len(new),
            "removed": len(removed),
            "unchanged": len(unchanged),
        },
        "outputs": {
            "what_changed": str(md_path),
            "new_papers": str(csv_path),
            "manifest": str(manifest_path),
        },
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest["outputs"]
