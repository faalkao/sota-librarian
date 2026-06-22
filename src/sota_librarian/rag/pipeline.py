"""Stage 5 local RAG/evidence synthesis pipeline."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import desc, select

from sota_librarian.config import Settings
from sota_librarian.db.models import ErrorWarning, SearchRun, SynthesisOutput
from sota_librarian.db.session import init_db, session_scope
from sota_librarian.rag.evidence_pack import build_evidence_pack
from sota_librarian.rag.question_classifier import classify_question
from sota_librarian.rag.retrieve import LocalRetriever
from sota_librarian.rag.synthesize import synthesise_answer
from sota_librarian.rag.validate_claims import validate_claims


@dataclass(slots=True)
class AskResult:
    run_id: str
    answer_id: str
    question: str
    question_type: str
    evidence_count: int
    citation_support_rate: float
    answer_path: str
    evidence_pack_path: str
    validation_path: str


class AskPipeline:
    """Ask questions over the local indexed corpus.

    This is local, auditable, and extractive. It does not call external LLMs.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def ask(self, question: str, run_id: str | None = "latest", top_k: int = 8) -> AskResult:
        init_db(self.settings)
        run = self._resolve_run(run_id)
        classification = classify_question(question)
        evidence = LocalRetriever(self.settings).retrieve(run, question, classification, top_k=top_k)
        pack = build_evidence_pack(question, classification.question_type, evidence)
        answer = synthesise_answer(pack)
        validation = validate_claims(answer.claims, pack)
        answer_id = f"ans_{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}_{uuid4().hex[:8]}"
        paths = self._write_outputs(run.run_id, answer_id, pack, answer.answer_markdown, validation.to_dict())
        self._persist(run.run_id, answer_id, question, classification.question_type, answer.answer_markdown, pack, validation.to_dict(), paths)
        return AskResult(
            run_id=run.run_id,
            answer_id=answer_id,
            question=question,
            question_type=classification.question_type,
            evidence_count=len(pack.items),
            citation_support_rate=validation.citation_support_rate,
            answer_path=str(paths["answer"]),
            evidence_pack_path=str(paths["evidence_pack"]),
            validation_path=str(paths["validation"]),
        )

    def _resolve_run(self, run_id: str | None) -> SearchRun:
        with session_scope(self.settings) as session:
            if run_id and run_id != "latest":
                run = session.scalar(select(SearchRun).where(SearchRun.run_id == run_id))
            else:
                run = session.scalar(
                    select(SearchRun)
                    .where(SearchRun.status.in_(["parsed_indexed_stage4", "acquired_stage3", "ranked_stage2"]))
                    .order_by(desc(SearchRun.created_at))
                )
            if not run:
                raise FileNotFoundError("No run found. Run discovery/ranking/acquisition/parsing first.")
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

    def _write_outputs(self, run_id: str, answer_id: str, pack, answer_markdown: str, validation: dict) -> dict[str, Path]:
        answer_dir = self.settings.app.run_dir / run_id / "answers" / answer_id
        answer_dir.mkdir(parents=True, exist_ok=True)
        answer_path = answer_dir / "answer.md"
        evidence_path = answer_dir / "evidence_pack.json"
        validation_path = answer_dir / "citation_validation.json"
        manifest_path = answer_dir / "answer_manifest.json"
        answer_path.write_text(answer_markdown, encoding="utf-8")
        evidence_path.write_text(json.dumps(pack.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        validation_path.write_text(json.dumps(validation, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "answer_id": answer_id,
                    "stage": "stage5_local_rag",
                    "created_at": datetime.now(UTC).isoformat(),
                    "outputs": {
                        "answer": str(answer_path),
                        "evidence_pack": str(evidence_path),
                        "citation_validation": str(validation_path),
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return {"answer": answer_path, "evidence_pack": evidence_path, "validation": validation_path, "manifest": manifest_path}

    def _persist(self, run_id: str, answer_id: str, question: str, question_type: str, answer_markdown: str, pack, validation: dict, paths: dict[str, Path]) -> None:
        with session_scope(self.settings) as session:
            session.add(
                SynthesisOutput(
                    synthesis_id=answer_id,
                    run_id=run_id,
                    question=question,
                    question_type=question_type,
                    answer_text=answer_markdown,
                    evidence_pack_json=json.dumps(pack.to_dict(), ensure_ascii=False),
                    validation_json=json.dumps(validation, ensure_ascii=False),
                    answer_path=str(paths["answer"]),
                    model_name="deterministic_extractive_stage5",
                )
            )
            if not pack.items:
                session.add(
                    ErrorWarning(
                        event_id=f"err_{uuid4().hex}",
                        run_id=run_id,
                        module="rag",
                        severity="warning",
                        paper_id=None,
                        message="No evidence retrieved for question.",
                        detail=question,
                    )
                )
