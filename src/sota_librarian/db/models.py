"""SQLAlchemy models for the initial SQLite schema.

These models are deliberately explicit and auditable. Later stages should extend
rather than replace them so that run provenance remains stable.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Optional

from sqlalchemy import Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass


class SearchRun(Base):
    __tablename__ = "search_runs"

    run_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    profile: Mapped[str] = mapped_column(String, nullable=False, default="ai_fast_moving")
    config_hash: Mapped[str] = mapped_column(String, nullable=False, default="stage0")
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)
    completed_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="created")
    source_set: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    source_queries: Mapped[list["SourceQuery"]] = relationship(back_populates="run")


class Topic(Base):
    __tablename__ = "topics"

    topic_id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class SourceQuery(Base):
    __tablename__ = "source_queries"

    source_query_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    source: Mapped[str] = mapped_column(String, nullable=False)
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    query_type: Mapped[Optional[str]] = mapped_column(String)
    facet: Mapped[Optional[str]] = mapped_column(String)
    executed_at: Mapped[Optional[str]] = mapped_column(String)
    status: Mapped[Optional[str]] = mapped_column(String)
    result_count: Mapped[Optional[int]] = mapped_column(Integer)

    run: Mapped[SearchRun] = relationship(back_populates="source_queries")


class RawSourceResult(Base):
    __tablename__ = "raw_source_results"

    raw_result_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    source_query_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("source_queries.source_query_id"), nullable=True
    )
    source: Mapped[str] = mapped_column(String, nullable=False)
    source_record_id: Mapped[Optional[str]] = mapped_column(String)
    raw_payload: Mapped[str] = mapped_column(Text, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String, nullable=False)
    retrieved_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class CanonicalPaper(Base):
    __tablename__ = "canonical_papers"

    paper_id: Mapped[str] = mapped_column(String, primary_key=True)
    canonical_title: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_title: Mapped[str] = mapped_column(Text, nullable=False)
    year: Mapped[Optional[int]] = mapped_column(Integer)
    publication_date: Mapped[Optional[str]] = mapped_column(String)
    venue: Mapped[Optional[str]] = mapped_column(Text)
    abstract: Mapped[Optional[str]] = mapped_column(Text)
    paper_type: Mapped[Optional[str]] = mapped_column(String)
    language: Mapped[Optional[str]] = mapped_column(String)
    is_retracted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)

    identifiers: Mapped[list["Identifier"]] = relationship(back_populates="paper")


class Identifier(Base):
    __tablename__ = "identifiers"
    __table_args__ = (UniqueConstraint("id_type", "id_value", name="uq_identifier_type_value"),)

    identifier_id: Mapped[str] = mapped_column(String, primary_key=True)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    id_type: Mapped[str] = mapped_column(String, nullable=False)
    id_value: Mapped[str] = mapped_column(String, nullable=False)
    source: Mapped[Optional[str]] = mapped_column(String)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    paper: Mapped[CanonicalPaper] = relationship(back_populates="identifiers")




class PaperRole(Base):
    __tablename__ = "paper_roles"

    role_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    role: Mapped[str] = mapped_column(String, nullable=False)
    confidence: Mapped[Optional[float]] = mapped_column(Float)
    evidence: Mapped[Optional[str]] = mapped_column(Text)
    method: Mapped[str] = mapped_column(String, nullable=False, default="deterministic_rules")
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class QualityTier(Base):
    __tablename__ = "quality_tiers"

    tier_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    tier: Mapped[str] = mapped_column(String, nullable=False)
    quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    hard_flags_json: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class RankingScore(Base):
    __tablename__ = "ranking_scores"

    ranking_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    total_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    topical_relevance: Mapped[Optional[float]] = mapped_column(Float)
    semantic_similarity: Mapped[Optional[float]] = mapped_column(Float)
    recency: Mapped[Optional[float]] = mapped_column(Float)
    citation_influence: Mapped[Optional[float]] = mapped_column(Float)
    citation_acceleration: Mapped[Optional[float]] = mapped_column(Float)
    venue_quality: Mapped[Optional[float]] = mapped_column(Float)
    methodological_importance: Mapped[Optional[float]] = mapped_column(Float)
    benchmark_relevance: Mapped[Optional[float]] = mapped_column(Float)
    dataset_relevance: Mapped[Optional[float]] = mapped_column(Float)
    review_value: Mapped[Optional[float]] = mapped_column(Float)
    critique_value: Mapped[Optional[float]] = mapped_column(Float)
    reproducibility: Mapped[Optional[float]] = mapped_column(Float)
    code_data: Mapped[Optional[float]] = mapped_column(Float)
    oa_availability: Mapped[Optional[float]] = mapped_column(Float)
    diversity: Mapped[Optional[float]] = mapped_column(Float)
    real_world_relevance: Mapped[Optional[float]] = mapped_column(Float)
    explanation: Mapped[Optional[str]] = mapped_column(Text)


class LegalAccessStatus(Base):
    __tablename__ = "legal_access_status"

    access_id: Mapped[str] = mapped_column(String, primary_key=True)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    oa_status: Mapped[Optional[str]] = mapped_column(String)
    legal_basis: Mapped[Optional[str]] = mapped_column(String)
    best_pdf_url: Mapped[Optional[str]] = mapped_column(Text)
    licence: Mapped[Optional[str]] = mapped_column(String)
    source: Mapped[Optional[str]] = mapped_column(String)
    decision: Mapped[str] = mapped_column(String, nullable=False)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text)
    checked_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class PDFRecord(Base):
    __tablename__ = "pdfs"
    __table_args__ = (UniqueConstraint("sha256", name="uq_pdf_sha256"),)

    pdf_id: Mapped[str] = mapped_column(String, primary_key=True)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    local_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    source_type: Mapped[Optional[str]] = mapped_column(String)
    legal_basis: Mapped[Optional[str]] = mapped_column(String)
    licence: Mapped[Optional[str]] = mapped_column(String)
    sha256: Mapped[str] = mapped_column(String, nullable=False)
    file_size_bytes: Mapped[Optional[int]] = mapped_column(Integer)
    downloaded_at: Mapped[Optional[str]] = mapped_column(String)
    user_provided: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    non_redistributable: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class OrganisationalAccessRequest(Base):
    __tablename__ = "organisational_access_requests"

    request_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    priority: Mapped[str] = mapped_column(String, nullable=False)
    full_citation: Mapped[Optional[str]] = mapped_column(Text)
    title: Mapped[Optional[str]] = mapped_column(Text)
    authors: Mapped[Optional[str]] = mapped_column(Text)
    year: Mapped[Optional[int]] = mapped_column(Integer)
    venue: Mapped[Optional[str]] = mapped_column(Text)
    doi: Mapped[Optional[str]] = mapped_column(String)
    publisher_url: Mapped[Optional[str]] = mapped_column(Text)
    semantic_scholar_id: Mapped[Optional[str]] = mapped_column(String)
    openalex_id: Mapped[Optional[str]] = mapped_column(String)
    arxiv_id: Mapped[Optional[str]] = mapped_column(String)
    pmid: Mapped[Optional[str]] = mapped_column(String)
    pmcid: Mapped[Optional[str]] = mapped_column(String)
    abstract: Mapped[Optional[str]] = mapped_column(Text)
    citation_counts_json: Mapped[Optional[str]] = mapped_column(Text)
    paper_role: Mapped[Optional[str]] = mapped_column(String)
    ranking_score: Mapped[Optional[float]] = mapped_column(Float)
    reason_important: Mapped[Optional[str]] = mapped_column(Text)
    access_attempts_json: Mapped[Optional[str]] = mapped_column(Text)
    suggested_route: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class ManualPDFUpload(Base):
    """User/organisation-provided PDF upload linked to a canonical paper.

    Stage 4 treats these as authorised local documents supplied by the user.
    They are marked non-redistributable by default through the linked PDFRecord.
    """

    __tablename__ = "manual_pdf_uploads"

    upload_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[Optional[str]] = mapped_column(ForeignKey("search_runs.run_id"), nullable=True)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    pdf_id: Mapped[str] = mapped_column(ForeignKey("pdfs.pdf_id"), nullable=False)
    original_path: Mapped[str] = mapped_column(Text, nullable=False)
    stored_path: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String, nullable=False)
    match_method: Mapped[str] = mapped_column(String, nullable=False)
    match_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    uploaded_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class ExtractedDocument(Base):
    """Parsed representation of a local PDF.

    The full extracted text and JSONL chunks are kept on disk; this table stores
    enough provenance to know which parser ran and whether extraction was usable.
    """

    __tablename__ = "extracted_documents"

    doc_id: Mapped[str] = mapped_column(String, primary_key=True)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    pdf_id: Mapped[str] = mapped_column(ForeignKey("pdfs.pdf_id"), nullable=False)
    extraction_method: Mapped[str] = mapped_column(String, nullable=False, default="pymupdf")
    text_quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    page_count: Mapped[Optional[int]] = mapped_column(Integer)
    full_text_path: Mapped[Optional[str]] = mapped_column(Text)
    structured_json_path: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class Section(Base):
    __tablename__ = "sections"

    section_id: Mapped[str] = mapped_column(String, primary_key=True)
    doc_id: Mapped[str] = mapped_column(ForeignKey("extracted_documents.doc_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    section_type: Mapped[str] = mapped_column(String, nullable=False, default="body")
    section_title: Mapped[Optional[str]] = mapped_column(Text)
    page_start: Mapped[Optional[int]] = mapped_column(Integer)
    page_end: Mapped[Optional[int]] = mapped_column(Integer)
    char_start: Mapped[Optional[int]] = mapped_column(Integer)
    char_end: Mapped[Optional[int]] = mapped_column(Integer)


class Chunk(Base):
    __tablename__ = "chunks"

    chunk_id: Mapped[str] = mapped_column(String, primary_key=True)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    pdf_id: Mapped[Optional[str]] = mapped_column(ForeignKey("pdfs.pdf_id"), nullable=True)
    section_type: Mapped[Optional[str]] = mapped_column(String)
    section_title: Mapped[Optional[str]] = mapped_column(Text)
    page_start: Mapped[Optional[int]] = mapped_column(Integer)
    page_end: Mapped[Optional[int]] = mapped_column(Integer)
    char_start: Mapped[Optional[int]] = mapped_column(Integer)
    char_end: Mapped[Optional[int]] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[Optional[int]] = mapped_column(Integer)
    evidence_id: Mapped[str] = mapped_column(String, nullable=False)


class SynthesisOutput(Base):
    """Stored local RAG answer and evidence-pack provenance.

    Stage 5 uses deterministic extractive synthesis. Later LLM-backed synthesis
    should still populate this table with model/prompt provenance.
    """

    __tablename__ = "synthesis_outputs"

    synthesis_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    question_type: Mapped[Optional[str]] = mapped_column(String)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_pack_json: Mapped[Optional[str]] = mapped_column(Text)
    validation_json: Mapped[Optional[str]] = mapped_column(Text)
    answer_path: Mapped[Optional[str]] = mapped_column(Text)
    model_name: Mapped[str] = mapped_column(String, nullable=False, default="deterministic_extractive_stage5")
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class ResearchStrategyReport(Base):
    """Stage 6 generated research-strategy report pack provenance."""

    __tablename__ = "research_strategy_reports"

    report_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    report_type: Mapped[str] = mapped_column(String, nullable=False, default="stage6_research_strategy_pack")
    output_dir: Mapped[str] = mapped_column(Text, nullable=False)
    manifest_path: Mapped[str] = mapped_column(Text, nullable=False)
    outputs_json: Mapped[Optional[str]] = mapped_column(Text)
    evidence_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class TopicMonitor(Base):
    """Stage 7 living-SOTA monitor definition.

    A monitor is intentionally lightweight: it points to a baseline run and stores
    the cadence requested by the user. Scheduling can be external cron/launchd,
    while `sota update` performs one monitored iteration.
    """

    __tablename__ = "topic_monitors"

    monitor_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    baseline_run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    cadence: Mapped[str] = mapped_column(String, nullable=False, default="weekly")
    enabled: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    last_run_id: Mapped[Optional[str]] = mapped_column(String)
    manifest_path: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class UpdateEvent(Base):
    """Stage 7 update/change event.

    Events are evidence for the monitoring report: new papers, no-longer-seen
    records, summary counts, and later citation/OA/version changes.
    """

    __tablename__ = "update_events"

    event_id: Mapped[str] = mapped_column(String, primary_key=True)
    monitor_id: Mapped[Optional[str]] = mapped_column(ForeignKey("topic_monitors.monitor_id"), nullable=True)
    baseline_run_id: Mapped[str] = mapped_column(ForeignKey("search_runs.run_id"), nullable=False)
    update_run_id: Mapped[Optional[str]] = mapped_column(String)
    event_type: Mapped[str] = mapped_column(String, nullable=False)
    paper_key: Mapped[Optional[str]] = mapped_column(String)
    paper_title: Mapped[Optional[str]] = mapped_column(Text)
    old_value: Mapped[Optional[str]] = mapped_column(Text)
    new_value: Mapped[Optional[str]] = mapped_column(Text)
    importance: Mapped[str] = mapped_column(String, nullable=False, default="info")
    detail_json: Mapped[Optional[str]] = mapped_column(Text)
    manifest_path: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class TopicWorkspace(Base):
    """Stage 8 topic workspace.

    Topic workspaces isolate relevance, rankings, and review decisions while the
    global canonical paper library remains shared across all topics.
    """

    __tablename__ = "topic_workspaces"

    topic_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_topic: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    profile: Mapped[str] = mapped_column(String, nullable=False, default="low_emission_rice")
    inclusion_criteria: Mapped[Optional[str]] = mapped_column(Text)
    exclusion_criteria: Mapped[Optional[str]] = mapped_column(Text)
    workspace_dir: Mapped[Optional[str]] = mapped_column(Text)
    active: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class TopicQueryPlan(Base):
    __tablename__ = "topic_query_plans"

    query_plan_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topic_workspaces.topic_id"), nullable=False)
    run_id: Mapped[Optional[str]] = mapped_column(String)
    facets_json: Mapped[str] = mapped_column(Text, nullable=False)
    synonyms_json: Mapped[Optional[str]] = mapped_column(Text)
    acronyms_json: Mapped[Optional[str]] = mapped_column(Text)
    query_families_json: Mapped[Optional[str]] = mapped_column(Text)
    source_queries_json: Mapped[Optional[str]] = mapped_column(Text)
    exclusion_terms_json: Mapped[Optional[str]] = mapped_column(Text)
    seed_papers_json: Mapped[Optional[str]] = mapped_column(Text)
    plan_path: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class TopicPaperLink(Base):
    __tablename__ = "topic_paper_links"
    __table_args__ = (UniqueConstraint("topic_id", "paper_id", name="uq_topic_paper"),)

    topic_paper_link_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topic_workspaces.topic_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    first_seen_run_id: Mapped[Optional[str]] = mapped_column(String)
    latest_run_id: Mapped[Optional[str]] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, nullable=False, default="candidate")
    user_visibility: Mapped[str] = mapped_column(String, nullable=False, default="visible")
    topic_role: Mapped[Optional[str]] = mapped_column(String)
    topic_tier: Mapped[Optional[str]] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class TopicRelevanceScore(Base):
    __tablename__ = "topic_relevance_scores"

    relevance_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topic_workspaces.topic_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    run_id: Mapped[Optional[str]] = mapped_column(String)
    title_relevance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    abstract_relevance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    facet_coverage: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    rice_domain_match: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    low_emission_ghg_match: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    mrv_accounting_match: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    scaling_adoption_match: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    economics_match: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    geography_match: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    negative_term_penalty: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    metadata_quality: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source_venue_credibility: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    legal_access_signal: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    fulltext_relevance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    human_feedback_adjustment: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    final_relevance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    evidence_ids_json: Mapped[Optional[str]] = mapped_column(Text)
    explanation: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class TopicRanking(Base):
    __tablename__ = "topic_rankings"

    topic_ranking_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topic_workspaces.topic_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    run_id: Mapped[Optional[str]] = mapped_column(String)
    rank: Mapped[Optional[int]] = mapped_column(Integer)
    total_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    relevance_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    global_quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    topic_role_importance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    topic_tier: Mapped[Optional[str]] = mapped_column(String)
    explanation: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class TopicReviewDecision(Base):
    __tablename__ = "topic_review_decisions"

    decision_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topic_workspaces.topic_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    decision: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    reviewer: Mapped[Optional[str]] = mapped_column(String)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class SourceContributionStat(Base):
    __tablename__ = "source_contribution_stats"

    stat_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topic_workspaces.topic_id"), nullable=False)
    run_id: Mapped[Optional[str]] = mapped_column(String)
    source: Mapped[str] = mapped_column(String, nullable=False)
    raw_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    normalised_candidates: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    canonical_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    topic_relevant: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tier_a_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tier_b_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    excluded_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unique_added_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class UncertainRelevanceQueue(Base):
    __tablename__ = "uncertain_relevance_queue"

    queue_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topic_workspaces.topic_id"), nullable=False)
    paper_id: Mapped[str] = mapped_column(ForeignKey("canonical_papers.paper_id"), nullable=False)
    run_id: Mapped[Optional[str]] = mapped_column(String)
    uncertainty_type: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text)
    suggested_action: Mapped[Optional[str]] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)
    updated_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class GoldenTopic(Base):
    __tablename__ = "golden_topics"

    golden_topic_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    fixture_path: Mapped[Optional[str]] = mapped_column(Text)
    expected_categories_json: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class GoldenExpectedPaper(Base):
    __tablename__ = "golden_expected_papers"

    expected_id: Mapped[str] = mapped_column(String, primary_key=True)
    golden_topic_id: Mapped[str] = mapped_column(ForeignKey("golden_topics.golden_topic_id"), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    doi: Mapped[Optional[str]] = mapped_column(String)
    arxiv_id: Mapped[Optional[str]] = mapped_column(String)
    category: Mapped[Optional[str]] = mapped_column(String)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class MissedPaperDiagnostic(Base):
    __tablename__ = "missed_paper_diagnostics"

    diagnostic_id: Mapped[str] = mapped_column(String, primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topic_workspaces.topic_id"), nullable=False)
    golden_topic_id: Mapped[Optional[str]] = mapped_column(String)
    expected_title: Mapped[Optional[str]] = mapped_column(Text)
    expected_category: Mapped[Optional[str]] = mapped_column(String)
    matched_paper_id: Mapped[Optional[str]] = mapped_column(String)
    diagnostic: Mapped[str] = mapped_column(String, nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


class ErrorWarning(Base):
    __tablename__ = "errors_warnings"

    event_id: Mapped[str] = mapped_column(String, primary_key=True)
    run_id: Mapped[Optional[str]] = mapped_column(String)
    module: Mapped[str] = mapped_column(String, nullable=False)
    severity: Mapped[str] = mapped_column(String, nullable=False)
    paper_id: Mapped[Optional[str]] = mapped_column(String)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String, default=utc_now_iso, nullable=False)


Index("idx_canonical_papers_normalized_title", CanonicalPaper.normalized_title)
Index("idx_source_queries_run_source", SourceQuery.run_id, SourceQuery.source)
Index("idx_ranking_run_total", RankingScore.run_id, RankingScore.total_score)
Index("idx_paper_roles_run_paper", PaperRole.run_id, PaperRole.paper_id)
Index("idx_quality_tiers_run_paper", QualityTier.run_id, QualityTier.paper_id)
Index("idx_chunks_paper", Chunk.paper_id)
Index("idx_manual_uploads_paper", ManualPDFUpload.paper_id)
Index("idx_extracted_documents_pdf", ExtractedDocument.pdf_id)
Index("idx_sections_doc", Section.doc_id)
Index("idx_synthesis_outputs_run", SynthesisOutput.run_id)
Index("idx_research_strategy_reports_run", ResearchStrategyReport.run_id)
Index("idx_topic_monitors_baseline", TopicMonitor.baseline_run_id)
Index("idx_update_events_monitor", UpdateEvent.monitor_id)
Index("idx_update_events_baseline", UpdateEvent.baseline_run_id)

Index("idx_topic_workspaces_topic", TopicWorkspace.normalized_topic)
Index("idx_topic_query_plans_topic", TopicQueryPlan.topic_id)
Index("idx_topic_paper_links_topic", TopicPaperLink.topic_id)
Index("idx_topic_paper_links_paper", TopicPaperLink.paper_id)
Index("idx_topic_relevance_topic_paper", TopicRelevanceScore.topic_id, TopicRelevanceScore.paper_id)
Index("idx_topic_rankings_topic", TopicRanking.topic_id, TopicRanking.rank)
Index("idx_topic_review_topic_paper", TopicReviewDecision.topic_id, TopicReviewDecision.paper_id)
Index("idx_source_contribution_topic", SourceContributionStat.topic_id)
Index("idx_uncertain_relevance_topic", UncertainRelevanceQueue.topic_id, UncertainRelevanceQueue.status)
