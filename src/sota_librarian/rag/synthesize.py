"""Grounded extractive answer synthesis.

Stage 5 deliberately provides a deterministic extractive synthesiser instead of
calling a cloud or local LLM. Later stages can replace this with an LLM while
keeping the EvidencePack contract and citation validation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sota_librarian.rag.evidence_pack import EvidencePack


@dataclass(slots=True)
class SynthesisedAnswer:
    answer_markdown: str
    claims: list[dict]
    uncertainty: str


def synthesise_answer(pack: EvidencePack, max_claims: int = 5) -> SynthesisedAnswer:
    if not pack.items:
        md = (
            "# Answer\n\n"
            "I did not find enough support for this question in the current local indexed corpus.\n\n"
            "# Evidence status\n\n"
            "No indexed evidence chunks were retrieved. Run `sota parse --run <run_id>` and `sota index --run <run_id>` after adding PDFs, or check the organisational access queue for missing papers.\n"
        )
        return SynthesisedAnswer(answer_markdown=md, claims=[], uncertainty="no_retrieved_evidence")

    claims = []
    seen = set()
    for item in pack.items:
        sentence = _best_sentence(item.snippet)
        if not sentence:
            sentence = item.snippet
        normalized = sentence.lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        claims.append(
            {
                "claim": sentence,
                "citation_key": item.citation_key,
                "evidence_id": item.evidence_id,
                "paper_id": item.paper_id,
                "title": item.title,
            }
        )
        if len(claims) >= max_claims:
            break

    lines = ["# Answer", ""]
    lines.append(
        "The current local corpus provides the following evidence-grounded points. "
        "This Stage 5 answer is extractive: it summarises retrieved passages and cites evidence IDs rather than using unsupported general knowledge."
    )
    lines.append("")
    for claim in claims:
        lines.append(f"- {claim['claim']} [{claim['citation_key']}]" )
    lines.append("")
    lines.append("# Evidence used")
    lines.append("")
    for item in pack.items:
        pages = _format_pages(item.page_start, item.page_end)
        year = f", {item.year}" if item.year else ""
        section = f"; section: {item.section_type}" if item.section_type else ""
        lines.append(
            f"- [{item.citation_key}] {item.title}{year} ({item.paper_id}; {item.evidence_id}{pages}{section}). "
            f"Snippet: {item.snippet}"
        )
    lines.append("")
    lines.append("# Uncertainty and limits")
    lines.append("")
    lines.append(
        "This answer is limited to indexed local chunks. It may miss important papers that have not yet been downloaded, manually uploaded, parsed, or indexed."
    )
    return SynthesisedAnswer(
        answer_markdown="\n".join(lines) + "\n",
        claims=claims,
        uncertainty="limited_to_local_indexed_evidence",
    )


def _best_sentence(snippet: str) -> str:
    cleaned = re.sub(r"\[[^\]]+\]", "", snippet)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 25]
    if not sentences:
        return cleaned[:320]
    return max(sentences[:4], key=len)[:420]


def _format_pages(start: int | None, end: int | None) -> str:
    if start is None and end is None:
        return ""
    if start == end or end is None:
        return f"; page {start}"
    return f"; pages {start}-{end}"
