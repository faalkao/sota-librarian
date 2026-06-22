"""Evidence pack construction for local RAG."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from sota_librarian.rag.retrieve import RetrievedEvidence


@dataclass(slots=True)
class EvidenceItem:
    citation_key: str
    evidence_id: str
    paper_id: str
    title: str
    year: int | None
    section_type: str | None
    page_start: int | None
    page_end: int | None
    snippet: str
    score: float


@dataclass(slots=True)
class EvidencePack:
    question: str
    question_type: str
    items: list[EvidenceItem]

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "question_type": self.question_type,
            "items": [asdict(item) for item in self.items],
        }


def build_evidence_pack(question: str, question_type: str, evidence: list[RetrievedEvidence]) -> EvidencePack:
    items = [
        EvidenceItem(
            citation_key=f"E{idx}",
            evidence_id=item.evidence_id,
            paper_id=item.paper_id,
            title=item.title,
            year=item.year,
            section_type=item.section_type,
            page_start=item.page_start,
            page_end=item.page_end,
            snippet=item.snippet,
            score=round(item.score, 4),
        )
        for idx, item in enumerate(evidence, start=1)
    ]
    return EvidencePack(question=question, question_type=question_type, items=items)
