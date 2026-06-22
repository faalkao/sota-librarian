"""Render Stage 6 Markdown/CSV research-strategy reports."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from sota_librarian.strategy.classify import (
    extract_dataset_rows,
    extract_gap_items,
    extract_implementation_items,
    extract_method_rows,
    select_foundational,
    select_newest_important,
    select_role,
    select_sota_shortlist,
)
from sota_librarian.strategy.models import RankedPaperLite, StrategyBundle


def write_strategy_reports(run_dir: Path, bundle: StrategyBundle) -> dict[str, str]:
    strategy_dir = run_dir / "strategy"
    strategy_dir.mkdir(parents=True, exist_ok=True)

    papers = bundle.ranked_papers
    snippets = bundle.evidence_snippets
    sota = select_sota_shortlist(papers)
    newest = select_newest_important(papers)
    foundational = select_foundational(papers)
    reviews = select_role(papers, {"review_survey"})
    benchmarks = select_role(papers, {"benchmark"})
    datasets = select_role(papers, {"dataset"})
    methods = select_role(papers, {"method", "sota", "foundation"})
    critiques = select_role(papers, {"critique", "negative_evidence", "replication"})
    applications = select_role(papers, {"application", "implementation_deployment", "policy_social_relevance"})

    method_rows = extract_method_rows(papers, snippets)
    dataset_rows = extract_dataset_rows(papers, snippets)
    gap_items = extract_gap_items(snippets)
    implementation_items = extract_implementation_items(papers, snippets)

    outputs = {
        "evidence_grounded_literature_brief": strategy_dir / "evidence_grounded_literature_brief.md",
        "proposal_evidence_pack": strategy_dir / "proposal_evidence_pack.md",
        "research_gaps": strategy_dir / "research_gaps.md",
        "methods_comparison_table": strategy_dir / "methods_comparison_table.csv",
        "dataset_benchmark_table": strategy_dir / "dataset_benchmark_table.csv",
        "reading_plan": strategy_dir / "reading_plan.md",
        "implementation_opportunities": strategy_dir / "implementation_opportunities.md",
        "sota_shortlist": strategy_dir / "sota_shortlist.md",
        "newest_important_papers": strategy_dir / "newest_important_papers.md",
        "foundational_papers": strategy_dir / "foundational_papers.md",
        "review_survey_papers": strategy_dir / "review_survey_papers.md",
        "benchmark_papers": strategy_dir / "benchmark_papers.md",
        "dataset_papers": strategy_dir / "dataset_papers.md",
        "method_papers": strategy_dir / "method_papers.md",
        "critique_limitation_papers": strategy_dir / "critique_limitation_papers.md",
        "real_world_application_papers": strategy_dir / "real_world_application_papers.md",
    }

    _write_literature_brief(outputs["evidence_grounded_literature_brief"], bundle, sota, newest, foundational, gap_items)
    _write_proposal_pack(outputs["proposal_evidence_pack"], bundle, sota, gap_items, implementation_items)
    _write_gaps(outputs["research_gaps"], bundle, gap_items)
    _write_csv(outputs["methods_comparison_table"], method_rows, ["paper_id", "title", "year", "role", "quality_tier", "total_score", "detected_method_terms", "evidence_ids", "evidence_summary"])
    _write_csv(outputs["dataset_benchmark_table"], dataset_rows, ["paper_id", "title", "year", "role", "detected_dataset_benchmark_terms", "evidence_ids", "evidence_summary"])
    _write_reading_plan(outputs["reading_plan"], bundle, sota, reviews, foundational)
    _write_implementation(outputs["implementation_opportunities"], bundle, implementation_items)
    _write_paper_list(outputs["sota_shortlist"], "SOTA Shortlist", sota)
    _write_paper_list(outputs["newest_important_papers"], "Newest Important Papers", newest)
    _write_paper_list(outputs["foundational_papers"], "Foundational Papers", foundational)
    _write_paper_list(outputs["review_survey_papers"], "Review and Survey Papers", reviews)
    _write_paper_list(outputs["benchmark_papers"], "Benchmark Papers", benchmarks)
    _write_paper_list(outputs["dataset_papers"], "Dataset Papers", datasets)
    _write_paper_list(outputs["method_papers"], "Method Papers", methods)
    _write_paper_list(outputs["critique_limitation_papers"], "Critique, Limitation, Negative-Evidence, and Replication Papers", critiques)
    _write_paper_list(outputs["real_world_application_papers"], "Real-World Application / Policy / Deployment Papers", applications)

    # Convenience copies at run root for established downstream workflows.
    for key in [
        "evidence_grounded_literature_brief",
        "proposal_evidence_pack",
        "research_gaps",
        "methods_comparison_table",
        "dataset_benchmark_table",
        "reading_plan",
        "implementation_opportunities",
        "sota_shortlist",
    ]:
        _copy_text_or_bytes(outputs[key], run_dir / outputs[key].name)

    manifest = {
        "run_id": bundle.run_id,
        "topic": bundle.topic,
        "stage": "stage6_research_strategy_reports",
        "input_counts": {
            "ranked_papers": len(bundle.ranked_papers),
            "local_evidence_snippets": len(bundle.evidence_snippets),
            "access_queue_items": bundle.access_queue_count,
            "downloaded_pdfs": bundle.downloaded_pdf_count,
        },
        "outputs": {key: str(path) for key, path in outputs.items()},
        "warnings": _warnings(bundle),
    }
    manifest_path = strategy_dir / "stage6_strategy_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "stage6_strategy_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    result = {key: str(path) for key, path in outputs.items()}
    result["stage6_strategy_manifest"] = str(manifest_path)
    return result


def _write_literature_brief(path: Path, bundle: StrategyBundle, sota: list[RankedPaperLite], newest: list[RankedPaperLite], foundational: list[RankedPaperLite], gaps: list[dict]) -> None:
    lines = [
        "# Evidence-Grounded Literature Brief",
        "",
        f"**Topic:** {bundle.topic}",
        "",
        "This Stage 6 brief is generated from local ranked metadata and indexed evidence chunks. It does not claim full field coverage beyond the current run and uploaded/downloaded corpus.",
        "",
        "## Corpus status",
        "",
        f"- Ranked papers available: **{len(bundle.ranked_papers)}**",
        f"- Local evidence snippets available: **{len(bundle.evidence_snippets)}**",
        f"- Downloaded/user-provided PDFs recorded: **{bundle.downloaded_pdf_count}**",
        f"- Important missing papers in access queue: **{bundle.access_queue_count}**",
        "",
        "## SOTA shortlist",
        "",
    ]
    lines += _paper_bullets(sota)
    lines += ["", "## Newest important papers", ""] + _paper_bullets(newest)
    lines += ["", "## Foundational / orientation papers", ""] + _paper_bullets(foundational)
    lines += ["", "## Evidence-backed gaps and limitations", ""]
    if gaps:
        for item in gaps:
            lines.append(f"- {item['gap_or_limitation']} ({item['source']})")
    else:
        lines.append("- No explicit limitation/gap passages were detected in the currently indexed local evidence. Add more PDFs or run targeted questions to improve this section.")
    lines += [
        "",
        "## Interpretation boundary",
        "",
        "Use this brief as a structured research starting point. Human review remains required for final SOTA claims, especially where important papers remain in the organisational access queue.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_proposal_pack(path: Path, bundle: StrategyBundle, sota: list[RankedPaperLite], gaps: list[dict], implementation_items: list[dict]) -> None:
    lines = [
        "# Proposal Evidence Pack",
        "",
        f"**Topic:** {bundle.topic}",
        "",
        "## Evidence-backed rationale",
        "",
        "The current corpus indicates a ranked body of relevant work that can support proposal scoping. The strongest proposal rationale should be grounded in the Tier A/B SOTA shortlist and explicit gap/limitation evidence below.",
        "",
        "## Key papers to cite first",
        "",
    ]
    lines += _paper_bullets(sota[:8])
    lines += ["", "## Candidate novelty/gap hooks", ""]
    if gaps:
        for idx, item in enumerate(gaps[:8], start=1):
            lines.append(f"{idx}. **Gap hook:** {item['gap_or_limitation']} ({item['source']})")
    else:
        lines.append("No explicit gap passages were detected yet; use the access queue and additional manual uploads to strengthen the novelty claim.")
    lines += ["", "## Implementation opportunities", ""]
    if implementation_items:
        for item in implementation_items[:8]:
            evidence = f" Evidence: {item['evidence_ids']}" if item.get("evidence_ids") else ""
            lines.append(f"- **{item['opportunity']}** — {item['rationale']}{evidence}")
    else:
        lines.append("No clear implementation opportunities were detected from local evidence yet. This may reflect missing PDFs rather than absence of practical potential.")
    lines += [
        "",
        "## Proposal work-package scaffold",
        "",
        "1. **WP1 — Evidence consolidation and dataset/method audit:** validate the SOTA shortlist, missing papers, datasets, and benchmarks.",
        "2. **WP2 — Method selection and baseline reproduction:** select deployable methods from the methods comparison table and reproduce a small benchmark.",
        "3. **WP3 — Domain adaptation / applied prototype:** adapt the strongest method family to the target real-world problem.",
        "4. **WP4 — Evaluation, risk, and stakeholder relevance:** evaluate uncertainty, limitations, reproducibility, and deployment constraints.",
        "",
        "## Access-risk note",
        "",
        f"The access queue currently contains **{bundle.access_queue_count}** important missing papers. Final proposal claims should be revisited after those papers are obtained and indexed.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_gaps(path: Path, bundle: StrategyBundle, gaps: list[dict]) -> None:
    lines = ["# Research Gaps and Limitations", "", f"**Topic:** {bundle.topic}", ""]
    if not gaps:
        lines.append("No explicit gap or limitation passages were detected in the indexed local corpus.")
    else:
        for idx, item in enumerate(gaps, start=1):
            lines.extend(
                [
                    f"## Gap {idx}",
                    "",
                    f"- **Evidence:** {item['gap_or_limitation']}",
                    f"- **Source:** {item['source']}",
                    f"- **Matched terms:** {item['matched_terms']}",
                    "",
                ]
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_reading_plan(path: Path, bundle: StrategyBundle, sota: list[RankedPaperLite], reviews: list[RankedPaperLite], foundational: list[RankedPaperLite]) -> None:
    lines = ["# Reading Plan", "", f"**Topic:** {bundle.topic}", "", "## 1. Orientation", ""]
    lines += _paper_bullets((reviews or foundational)[:5])
    lines += ["", "## 2. Core SOTA / method papers", ""] + _paper_bullets(sota[:8])
    lines += ["", "## 3. Deepening and validation", ""] + _paper_bullets(foundational[:8])
    lines += ["", "## 4. Access queue", "", f"Before finalising conclusions, obtain and index the **{bundle.access_queue_count}** queued important papers where possible."]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_implementation(path: Path, bundle: StrategyBundle, implementation_items: list[dict]) -> None:
    lines = ["# Implementation Opportunities", "", f"**Topic:** {bundle.topic}", ""]
    if not implementation_items:
        lines.append("No explicit implementation/deployment opportunities were detected in the currently indexed evidence.")
    else:
        for idx, item in enumerate(implementation_items, start=1):
            lines.extend(
                [
                    f"## Opportunity {idx}: {item['opportunity']}",
                    "",
                    f"- **Paper ID:** {item['paper_id']}",
                    f"- **Role:** {item['role']}",
                    f"- **Quality tier:** {item['quality_tier']}",
                    f"- **Rationale:** {item['rationale']}",
                    f"- **Evidence IDs:** {item['evidence_ids'] or 'not available'}",
                    f"- **Detected terms:** {item['detected_terms'] or 'none'}",
                    "",
                ]
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_paper_list(path: Path, title: str, papers: list[RankedPaperLite]) -> None:
    lines = [f"# {title}", ""]
    if not papers:
        lines.append("No papers matched this category in the current run.")
    else:
        lines += _paper_bullets(papers)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _paper_bullets(papers: list[RankedPaperLite]) -> list[str]:
    if not papers:
        return ["- No matching papers in current run."]
    lines = []
    for paper in papers:
        year = f" ({paper.year})" if paper.year else ""
        doi = f" DOI: {paper.doi}." if paper.doi else ""
        lines.append(
            f"- **{paper.title}**{year} — `{paper.paper_id}`; role: `{paper.role}`; tier: `{paper.quality_tier}`; score: `{paper.total_score:.3f}`.{doi}"
        )
    return lines


def _write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def _copy_text_or_bytes(source: Path, destination: Path) -> None:
    if source.suffix.lower() in {".md", ".csv", ".json", ".bib", ".ris"}:
        destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    else:
        destination.write_bytes(source.read_bytes())


def _warnings(bundle: StrategyBundle) -> list[str]:
    warnings = []
    if not bundle.evidence_snippets:
        warnings.append("No indexed evidence snippets were available; reports rely on ranked metadata only.")
    if bundle.access_queue_count:
        warnings.append(f"{bundle.access_queue_count} important papers remain in the organisational access queue.")
    return warnings
