"""Relational data model. See docs/TECHNICAL_ARCHITECTURE.md section 3."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# --- SEC entities ---------------------------------------------------------------------------


class Company(TimestampMixin, Base):
    __tablename__ = "companies"
    id: Mapped[int] = mapped_column(primary_key=True)
    cik: Mapped[str] = mapped_column(String(10), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    tickers: Mapped[list[str]] = mapped_column(JSON, default=list)
    exchanges: Mapped[list[str]] = mapped_column(JSON, default=list)
    sic: Mapped[str | None] = mapped_column(String(8))
    sic_description: Mapped[str | None] = mapped_column(String(200))
    fiscal_year_end: Mapped[str | None] = mapped_column(String(4))  # MMDD
    state_of_incorporation: Mapped[str | None] = mapped_column(String(10))
    submissions_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    facts_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    filings: Mapped[list["Filing"]] = relationship(back_populates="company")

    @property
    def ticker(self) -> str | None:
        return self.tickers[0] if self.tickers else None


class Filing(TimestampMixin, Base):
    __tablename__ = "filings"
    __table_args__ = (Index("ix_filings_company_form_fy", "company_id", "form", "fiscal_year"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    accession_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    form: Mapped[str] = mapped_column(String(12), nullable=False)
    filing_date: Mapped[date] = mapped_column(Date, nullable=False)
    report_date: Mapped[date | None] = mapped_column(Date)
    acceptance_datetime: Mapped[str | None] = mapped_column(String(32))
    fiscal_year: Mapped[int | None] = mapped_column(Integer)
    fiscal_period: Mapped[str | None] = mapped_column(String(4))
    fiscal_year_source: Mapped[str | None] = mapped_column(String(16))  # dei | companyfacts | derived
    primary_document: Mapped[str | None] = mapped_column(String(200))
    primary_doc_description: Mapped[str | None] = mapped_column(String(200))
    items: Mapped[str | None] = mapped_column(String(100))
    is_inline_xbrl: Mapped[bool] = mapped_column(Boolean, default=False)
    index_url: Mapped[str] = mapped_column(String(300), nullable=False)
    primary_document_url: Mapped[str | None] = mapped_column(String(400))
    status: Mapped[str] = mapped_column(String(16), default="discovered", nullable=False)
    status_detail: Mapped[str | None] = mapped_column(Text)
    last_error: Mapped[str | None] = mapped_column(Text)
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    company: Mapped[Company] = relationship(back_populates="filings")
    documents: Mapped[list["FilingDocument"]] = relationship(back_populates="filing")


class FilingDocument(TimestampMixin, Base):
    __tablename__ = "filing_documents"
    __table_args__ = (UniqueConstraint("filing_id", "url", name="uq_document_filing_url"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id", ondelete="RESTRICT"), nullable=False)
    url: Mapped[str] = mapped_column(String(400), nullable=False)
    document_type: Mapped[str] = mapped_column(String(20), default="primary")
    sha256: Mapped[str | None] = mapped_column(String(64))
    byte_size: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(String(100))
    cache_path: Mapped[str | None] = mapped_column(String(400))
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    canonical_text: Mapped[str | None] = mapped_column(Text)
    processed_version: Mapped[str | None] = mapped_column(String(20))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_report: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    filing: Mapped[Filing] = relationship(back_populates="documents")


class FilingSection(TimestampMixin, Base):
    __tablename__ = "filing_sections"
    __table_args__ = (Index("ix_sections_doc_version_item", "document_id", "pipeline_version", "item_code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("filing_documents.id", ondelete="CASCADE"), nullable=False)
    pipeline_version: Mapped[str] = mapped_column(String(20), nullable=False)
    item_code: Mapped[str] = mapped_column(String(12), nullable=False)
    note_number: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(400), nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    detection_method: Mapped[str] = mapped_column(String(40), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("filing_sections.id", ondelete="CASCADE"))


class FinancialTable(TimestampMixin, Base):
    __tablename__ = "financial_tables"
    __table_args__ = (Index("ix_tables_doc_version", "document_id", "pipeline_version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("filing_documents.id", ondelete="CASCADE"), nullable=False)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("filing_sections.id", ondelete="SET NULL"))
    pipeline_version: Mapped[str] = mapped_column(String(20), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    caption: Mapped[str | None] = mapped_column(Text)
    unit_text: Mapped[str | None] = mapped_column(String(200))
    scale: Mapped[int | None] = mapped_column(Integer)  # power of ten: 6 = millions
    currency: Mapped[str | None] = mapped_column(String(8))
    column_headers: Mapped[list[Any]] = mapped_column(JSON, default=list)
    rows: Mapped[list[Any]] = mapped_column(JSON, default=list)
    footnotes: Mapped[list[Any]] = mapped_column(JSON, default=list)


class FinancialFact(TimestampMixin, Base):
    __tablename__ = "financial_facts"
    __table_args__ = (
        UniqueConstraint(
            "filing_id", "source", "concept", "unit", "period_start", "period_end", "dims_key", name="uq_fact_identity"
        ),
        Index("ix_facts_company_concept_end", "company_id", "concept", "period_end"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id", ondelete="RESTRICT"), nullable=False)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("filing_documents.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # inline | companyfacts
    concept: Mapped[str] = mapped_column(String(200), nullable=False)
    unit: Mapped[str] = mapped_column(String(60), nullable=False)
    value: Mapped[str] = mapped_column(String(64), nullable=False)  # exact decimal text
    value_float: Mapped[float] = mapped_column(Float, nullable=False)
    decimals: Mapped[int | None] = mapped_column(Integer)
    tolerance: Mapped[float] = mapped_column(Float, nullable=False)
    tolerance_inferred: Mapped[bool] = mapped_column(Boolean, default=False)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    dims_key: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    dimensions: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    context_ref: Mapped[str | None] = mapped_column(String(200))
    start_offset: Mapped[int | None] = mapped_column(Integer)
    end_offset: Mapped[int | None] = mapped_column(Integer)
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    sign_negated: Mapped[bool] = mapped_column(Boolean, default=False)
    scale_attr: Mapped[int | None] = mapped_column(Integer)
    fiscal_year: Mapped[int | None] = mapped_column(Integer)
    fiscal_period: Mapped[str | None] = mapped_column(String(4))
    form: Mapped[str] = mapped_column(String(12), nullable=False)
    filed: Mapped[date] = mapped_column(Date, nullable=False)


# --- NLP entities ---------------------------------------------------------------------------


class EvidencePassage(TimestampMixin, Base):
    __tablename__ = "evidence_passages"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("filing_documents.id", ondelete="CASCADE"), nullable=False)
    section_id: Mapped[int] = mapped_column(ForeignKey("filing_sections.id", ondelete="CASCADE"), nullable=False, index=True)
    pipeline_version: Mapped[str] = mapped_column(String(20), nullable=False)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)


class Claim(TimestampMixin, Base):
    __tablename__ = "claims"
    __table_args__ = (
        Index("ix_claims_company_fy_type", "company_id", "fiscal_year", "claim_type"),
        Index("ix_claims_filing", "filing_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id", ondelete="RESTRICT"), nullable=False)
    document_id: Mapped[int] = mapped_column(ForeignKey("filing_documents.id", ondelete="CASCADE"), nullable=False)
    section_id: Mapped[int] = mapped_column(ForeignKey("filing_sections.id", ondelete="CASCADE"), nullable=False)
    passage_id: Mapped[int] = mapped_column(ForeignKey("evidence_passages.id", ondelete="CASCADE"), nullable=False)
    pipeline_version: Mapped[str] = mapped_column(String(20), nullable=False)
    fiscal_year: Mapped[int | None] = mapped_column(Integer)
    filing_date: Mapped[date] = mapped_column(Date, nullable=False)
    section_code: Mapped[str] = mapped_column(String(12), nullable=False)
    claim_type: Mapped[str] = mapped_column(String(40), nullable=False)
    secondary_types: Mapped[list[str]] = mapped_column(JSON, default=list)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    predicate: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    numbers: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    unit: Mapped[str | None] = mapped_column(String(40))
    currency: Mapped[str | None] = mapped_column(String(8))
    period: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    scope: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    conditions: Mapped[list[str]] = mapped_column(JSON, default=list)
    modality: Mapped[str] = mapped_column(String(20), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)


class ClaimEmbedding(Base):
    __tablename__ = "claim_embeddings"
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id", ondelete="CASCADE"), primary_key=True)
    model: Mapped[str] = mapped_column(String(200), nullable=False)
    dim: Mapped[int] = mapped_column(Integer, nullable=False)
    vector: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


# --- Investigation entities ------------------------------------------------------------------


class Investigation(TimestampMixin, Base):
    __tablename__ = "investigations"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    topic_key: Mapped[str] = mapped_column(String(60), nullable=False)
    topic_query: Mapped[str | None] = mapped_column(String(400))
    fiscal_year_from: Mapped[int] = mapped_column(Integer, nullable=False)
    fiscal_year_to: Mapped[int] = mapped_column(Integer, nullable=False)
    filing_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InvestigationRun(TimestampMixin, Base):
    __tablename__ = "investigation_runs"
    __table_args__ = (UniqueConstraint("investigation_id", "run_number", name="uq_run_number"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    investigation_id: Mapped[int] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False)
    run_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False)
    stage: Mapped[str | None] = mapped_column(String(40))
    progress: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    config_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    counts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Comparison(TimestampMixin, Base):
    __tablename__ = "comparisons"
    __table_args__ = (Index("ix_comparisons_run_outcome", "run_id", "outcome"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("investigation_runs.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # text_pair | fact_pair | omission
    earlier_claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    later_claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    earlier_fact_id: Mapped[int | None] = mapped_column(ForeignKey("financial_facts.id", ondelete="SET NULL"))
    later_fact_id: Mapped[int | None] = mapped_column(ForeignKey("financial_facts.id", ondelete="SET NULL"))
    earlier_fiscal_year: Mapped[int | None] = mapped_column(Integer)
    later_fiscal_year: Mapped[int | None] = mapped_column(Integer)
    subject: Mapped[str | None] = mapped_column(String(300))
    alignment_score: Mapped[float | None] = mapped_column(Float)
    components: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    temporal_relation: Mapped[str | None] = mapped_column(String(30))
    numeric: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    semantic: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)  # finding | stable | suppressed | rejected
    outcome_reason: Mapped[str | None] = mapped_column(Text)


class Finding(TimestampMixin, Base):
    __tablename__ = "findings"
    __table_args__ = (
        UniqueConstraint("run_id", "fingerprint", name="uq_finding_run_fingerprint"),
        Index("ix_findings_inv_status_cat", "investigation_id", "status", "category"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("investigation_runs.id", ondelete="CASCADE"), nullable=False)
    investigation_id: Mapped[int] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False)
    comparison_id: Mapped[int | None] = mapped_column(ForeignKey("comparisons.id", ondelete="SET NULL"))
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    topic: Mapped[str] = mapped_column(String(60), nullable=False)
    subject: Mapped[str] = mapped_column(String(300), nullable=False)
    title: Mapped[str] = mapped_column(String(400), nullable=False)
    earlier_filing_id: Mapped[int | None] = mapped_column(ForeignKey("filings.id", ondelete="RESTRICT"))
    later_filing_id: Mapped[int | None] = mapped_column(ForeignKey("filings.id", ondelete="RESTRICT"))
    earlier_claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    later_claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id", ondelete="SET NULL"))
    earlier_fact_id: Mapped[int | None] = mapped_column(ForeignKey("financial_facts.id", ondelete="SET NULL"))
    later_fact_id: Mapped[int | None] = mapped_column(ForeignKey("financial_facts.id", ondelete="SET NULL"))
    earlier_period: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    later_period: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_source: Mapped[str] = mapped_column(String(20), default="rules")
    contextual_reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    numeric_comparison: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    alignment: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    signal: Mapped[str] = mapped_column(String(10), nullable=False)
    signal_score: Mapped[float] = mapped_column(Float, nullable=False)
    signal_components: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    evidence_coverage: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    coverage_ratio: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="unreviewed", nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    llm: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    evidence: Mapped[list["FindingEvidence"]] = relationship(back_populates="finding", order_by="FindingEvidence.id")


class FindingEvidence(TimestampMixin, Base):
    __tablename__ = "finding_evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(12), nullable=False)  # earlier | later | context
    filing_id: Mapped[int] = mapped_column(ForeignKey("filings.id", ondelete="RESTRICT"), nullable=False)
    document_id: Mapped[int] = mapped_column(ForeignKey("filing_documents.id", ondelete="CASCADE"), nullable=False)
    section_id: Mapped[int | None] = mapped_column(ForeignKey("filing_sections.id", ondelete="SET NULL"))
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    highlights: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    label: Mapped[str | None] = mapped_column(String(300))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    source_url: Mapped[str | None] = mapped_column(Text)

    finding: Mapped[Finding] = relationship(back_populates="evidence")


class ReviewEvent(Base):
    __tablename__ = "review_events"
    __table_args__ = (Index("ix_review_events_finding_time", "finding_id", "created_at"),
                      Index("ux_review_events_request_id", "request_id", unique=True))
    id: Mapped[int] = mapped_column(primary_key=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)  # status | comment | undo (restores the previous status) | carry_over (system)
    previous_status: Mapped[str | None] = mapped_column(String(24))
    new_status: Mapped[str | None] = mapped_column(String(24))
    note: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(String(80), default="analyst", nullable=False)
    # Client-supplied Idempotency-Key: a replayed submission returns the original event instead of adding another.
    request_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


# --- Operations ------------------------------------------------------------------------------


class IngestionJob(TimestampMixin, Base):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        Index(
            "uq_jobs_active_dedupe",
            "dedupe_key",
            unique=True,
            sqlite_where=text("status IN ('queued','running')"),
            postgresql_where=text("status IN ('queued','running')"),
        ),
        Index("ix_jobs_status_next", "status", "next_attempt_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    dedupe_key: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    filing_id: Mapped[int | None] = mapped_column(ForeignKey("filings.id", ondelete="SET NULL"))
    run_id: Mapped[int | None] = mapped_column(ForeignKey("investigation_runs.id", ondelete="SET NULL"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ModelUsage(TimestampMixin, Base):
    __tablename__ = "model_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("investigation_runs.id", ondelete="SET NULL"), index=True)
    finding_id: Mapped[int | None] = mapped_column(ForeignKey("findings.id", ondelete="SET NULL"))
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    task: Mapped[str] = mapped_column(String(40), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd_estimate: Mapped[float | None] = mapped_column(Float, default=0.0)  # None: no published price for the model
    error_kind: Mapped[str | None] = mapped_column(String(30))
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
