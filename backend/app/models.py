"""SQLAlchemy models for OMNIS X. JSON columns hold structured, schema-validated analysis payloads;
relational columns hold everything that is searched, filtered or joined."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from .clock import now
from .db import Base


class IdCounter(Base):
    __tablename__ = "id_counters"
    prefix: Mapped[str] = mapped_column(String(16), primary_key=True)
    value: Mapped[int] = mapped_column(Integer, default=0)


def next_id(db: Session, prefix: str, width: int = 4) -> str:
    row = db.get(IdCounter, prefix)
    if row is None:
        row = IdCounter(prefix=prefix, value=0)
        db.add(row)
    row.value += 1
    db.flush()
    return f"{prefix}-{row.value:0{width}d}"


class Organisation(Base):
    __tablename__ = "organisations"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    org_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    handle: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(32), default="citizen")  # citizen|analyst|investigator|supervisor|auditor|admin
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    email: Mapped[str] = mapped_column(String(200), default="", index=True)
    password_hash: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(16), default="active")  # pending|active|suspended
    team_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    org_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    mfa_secret: Mapped[str] = mapped_column(String(64), default="")
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    requested_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    mfa_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    purpose: Mapped[str] = mapped_column(String(16), default="session")  # session | mfa_challenge
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(300), default="")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class LoginCode(Base):
    __tablename__ = "login_codes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(200), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class CaseAssignment(Base):
    __tablename__ = "case_assignments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    team_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    case_role: Mapped[str] = mapped_column(String(16), default="member")  # lead | member | reviewer
    assigned_by: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class CaseShare(Base):
    __tablename__ = "case_shares"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    org_id: Mapped[str] = mapped_column(String(16), index=True)
    shared_by: Mapped[str] = mapped_column(String(64), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AccessRequest(Base):
    __tablename__ = "access_requests"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    investigation_id: Mapped[str] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|approved|denied
    decided_by: Mapped[str] = mapped_column(String(64), default="")
    decision_note: Mapped[str] = mapped_column(Text, default="")
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class EvidenceRequest(Base):
    __tablename__ = "evidence_requests"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    gap_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(32))
    reporter_user_id: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(240), default="")
    status: Mapped[str] = mapped_column(String(16), default="open")  # open|answered|closed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class RequestMessage(Base):
    __tablename__ = "request_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("evidence_requests.id", ondelete="CASCADE"), index=True)
    author_user_id: Mapped[str] = mapped_column(String(32))
    author_role: Mapped[str] = mapped_column(String(16))
    body: Mapped[str] = mapped_column(Text, default="")
    evidence_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class CustodyEvent(Base):
    __tablename__ = "custody_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evidence_id: Mapped[str] = mapped_column(String(16), index=True)
    incident_id: Mapped[str] = mapped_column(String(16), index=True)
    user: Mapped[str] = mapped_column(String(64), default="system")
    action: Mapped[str] = mapped_column(String(16))  # ingest|view|download|export
    sha256_expected: Mapped[str] = mapped_column(String(64), default="")
    sha256_actual: Mapped[str] = mapped_column(String(64), default="")
    integrity: Mapped[str] = mapped_column(String(16), default="n/a")  # ok|mismatch|n/a|baseline
    ip: Mapped[str] = mapped_column(String(64), default="")
    at: Mapped[datetime] = mapped_column(DateTime, default=now)


class IndicatorWatch(Base):
    __tablename__ = "indicator_watches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String(32), index=True)
    indicator_type: Mapped[str] = mapped_column(String(24))
    normalized: Mapped[str] = mapped_column(String(512), index=True)
    label: Mapped[str] = mapped_column(String(512), default="")
    investigation_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Investigation(Base):
    __tablename__ = "investigations"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="open")  # open | in_progress | closed
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    severity: Mapped[str] = mapped_column(String(16), default="unassessed")
    confidence_level: Mapped[str] = mapped_column(String(16), default="very_low")
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    completeness_level: Mapped[str] = mapped_column(String(16), default="early_stage")
    completeness_score: Mapped[float] = mapped_column(Float, default=0.0)
    conclusion: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    team_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    org_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    priority: Mapped[str] = mapped_column(String(12), default="normal")  # low|normal|high|urgent
    due_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    incidents: Mapped[list["Incident"]] = relationship(back_populates="investigation", order_by="Incident.id")


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    investigation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("investigations.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(48), default="unknown")  # as reported
    detected_category: Mapped[str] = mapped_column(String(48), default="unassessed")  # as analysed
    claimed_org: Mapped[str] = mapped_column(String(160), default="")
    source_type: Mapped[str] = mapped_column(String(24), default="manual")
    observed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    content_text: Mapped[str] = mapped_column(Text, default="")  # privacy-masked combined text
    status: Mapped[str] = mapped_column(String(24), default="new")
    severity: Mapped[str] = mapped_column(String(16), default="unassessed", index=True)
    confidence_level: Mapped[str] = mapped_column(String(16), default="very_low")
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    completeness_level: Mapped[str] = mapped_column(String(16), default="early_stage")
    completeness_score: Mapped[float] = mapped_column(Float, default=0.0)
    summary: Mapped[str] = mapped_column(Text, default="")
    analysis: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    privacy: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    confidence_history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    impact_assumptions: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    analysis_mode: Mapped[str] = mapped_column(String(24), default="deterministic")
    reporter_alias: Mapped[str] = mapped_column(String(64), default="")
    reporter_user_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    consent: Mapped[str] = mapped_column(String(24), default="anonymous")  # anonymous|investigators_only|contact_ok
    org_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    investigation: Mapped[Optional[Investigation]] = relationship(back_populates="incidents")
    evidence: Mapped[list["Evidence"]] = relationship(back_populates="incident", cascade="all, delete-orphan", order_by="Evidence.id")
    indicators: Mapped[list["Indicator"]] = relationship(back_populates="incident", cascade="all, delete-orphan", order_by="Indicator.id")
    dna: Mapped[Optional["IncidentDNA"]] = relationship(back_populates="incident", cascade="all, delete-orphan", uselist=False)


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # text | url | email | image | pdf | qr
    filename: Mapped[str] = mapped_column(String(255), default="")
    stored_path: Mapped[str] = mapped_column(String(512), default="")
    content_bytes: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    mime: Mapped[str] = mapped_column(String(64), default="text/plain")
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), default="", index=True)
    stored_sha256: Mapped[str] = mapped_column(String(64), default="")
    submitted_by: Mapped[str] = mapped_column(String(64), default="")
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    perceptual_hash: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    incident: Mapped[Incident] = relationship(back_populates="evidence")


class Indicator(Base):
    __tablename__ = "indicators"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    type: Mapped[str] = mapped_column(String(24), index=True)  # domain | url | email | phone_hash | ip | wallet | reference_code
    value: Mapped[str] = mapped_column(String(512))  # display-safe (defanged / masked)
    normalized: Mapped[str] = mapped_column(String(512), index=True)  # comparison key
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    incident: Mapped[Incident] = relationship(back_populates="indicators")


class IncidentDNA(Base):
    __tablename__ = "incident_dna"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), unique=True)
    schema_version: Mapped[str] = mapped_column(String(8))
    fingerprint: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    attribute_confidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    unknowns: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    semantic_terms: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    incident: Mapped[Incident] = relationship(back_populates="dna")


class Relationship(Base):
    __tablename__ = "relationships"
    __table_args__ = (UniqueConstraint("source_id", "target_id", name="uq_rel_pair"),)
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    target_id: Mapped[str] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    rel_type: Mapped[str] = mapped_column(String(32))
    nature: Mapped[str] = mapped_column(String(16))  # observed | inferred
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    confidence_level: Mapped[str] = mapped_column(String(16), default="very_low")
    features: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    supporting: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    contradicting: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    explanation: Mapped[str] = mapped_column(Text, default="")
    verification_status: Mapped[str] = mapped_column(String(24), default="proposed")
    coincidence: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Hypothesis(Base):
    __tablename__ = "hypotheses"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    investigation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True, nullable=True)
    kind: Mapped[str] = mapped_column(String(24))  # relationship | campaign | classification
    subject_key: Mapped[str] = mapped_column(String(160), index=True)  # stable key for re-evaluation
    incident_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    relationship_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    statement: Mapped[str] = mapped_column(Text)
    stages: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    confidence_level: Mapped[str] = mapped_column(String(16), default="very_low")
    conclusion: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(32), default="open")
    review_status: Mapped[str] = mapped_column(String(24), default="pending")
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Contradiction(Base):
    __tablename__ = "contradictions"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    investigation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True, nullable=True)
    subject_key: Mapped[str] = mapped_column(String(200), unique=True)
    ctype: Mapped[str] = mapped_column(String(32))
    incident_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    hypothesis_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    claim_a: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    claim_b: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    significance: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="unresolved")
    resolution: Mapped[str] = mapped_column(Text, default="")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class EvidenceGap(Base):
    __tablename__ = "evidence_gaps"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    investigation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True, nullable=True)
    subject_key: Mapped[str] = mapped_column(String(200), unique=True)
    incident_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    title: Mapped[str] = mapped_column(String(240))
    why_it_matters: Mapped[str] = mapped_column(Text)
    resolves: Mapped[list[str]] = mapped_column(JSON, default=list)
    priority: Mapped[str] = mapped_column(String(12), default="medium")
    priority_score: Mapped[float] = mapped_column(Float, default=0.0)
    priority_reason: Mapped[str] = mapped_column(Text, default="")
    next_safe_step: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | provided | not_obtainable | resolved
    outcome: Mapped[str] = mapped_column(String(32), default="")  # e.g. confirmed_sent | confirmed_not_sent
    note: Mapped[str] = mapped_column(Text, default="")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class TimelineEvent(Base):
    """The investigation event log: powers the Timeline, Time Machine and Replay."""
    __tablename__ = "timeline_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True, nullable=True)
    incident_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(40), index=True)
    actor: Mapped[str] = mapped_column(String(32), default="ORACLE")
    title: Mapped[str] = mapped_column(String(240))
    description: Mapped[str] = mapped_column(Text, default="")
    input: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    why_it_matters: Mapped[str] = mapped_column(Text, default="")
    refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    user_handle: Mapped[str] = mapped_column(String(64), default="")
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    investigation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("investigations.id", ondelete="CASCADE"), index=True, nullable=True)
    title: Mapped[str] = mapped_column(String(240))
    content: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class CommunityReport(Base):
    __tablename__ = "community_reports"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    alias_mode: Mapped[str] = mapped_column(String(16), default="anonymous")  # anonymous | pseudonymous
    pseudonym: Mapped[str] = mapped_column(String(64), default="")
    deletion_token_hash: Mapped[str] = mapped_column(String(64))
    masked_text: Mapped[str] = mapped_column(Text)
    indicators: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    category: Mapped[str] = mapped_column(String(48), default="unknown")
    claimed_org: Mapped[str] = mapped_column(String(160), default="")
    language: Mapped[str] = mapped_column(String(32), default="unknown")
    status: Mapped[str] = mapped_column(String(24), default="pending_review")
    duplicate_of: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    similarity_to_duplicate: Mapped[float] = mapped_column(Float, default=0.0)
    moderation_note: Mapped[str] = mapped_column(Text, default="")
    retention_days: Mapped[int] = mapped_column(Integer, default=90)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    linked_incident_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    reporter_user_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    consent: Mapped[str] = mapped_column(String(24), default="anonymous")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class ReferenceIdentity(Base):
    __tablename__ = "reference_identities"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list)
    official_domains: Mapped[list[str]] = mapped_column(JSON, default=list)
    official_emails: Mapped[list[str]] = mapped_column(JSON, default=list)
    official_phones: Mapped[list[str]] = mapped_column(JSON, default=list)
    brand_colors: Mapped[list[str]] = mapped_column(JSON, default=list)
    communication_policies: Mapped[list[str]] = mapped_column(JSON, default=list)
    visual_notes: Mapped[str] = mapped_column(Text, default="")
    reference_image_hash: Mapped[str] = mapped_column(String(32), default="")
    source_note: Mapped[str] = mapped_column(Text, default="Manually supplied")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_type: Mapped[str] = mapped_column(String(24))
    target_id: Mapped[str] = mapped_column(String(16), index=True)
    decision: Mapped[str] = mapped_column(String(32))
    reasoning: Mapped[str] = mapped_column(Text, default="")
    reviewer: Mapped[str] = mapped_column(String(64), default="system")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String(48))
    target: Mapped[str] = mapped_column(String(64), default="")
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    actor: Mapped[str] = mapped_column(String(64), default="system")
    ip: Mapped[str] = mapped_column(String(64), default="")
    at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    level: Mapped[str] = mapped_column(String(16), default="info")
    link: Mapped[str] = mapped_column(String(200), default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    user_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)  # None = officials with case access
    investigation_id: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON)


class StagedSubmission(Base):
    __tablename__ = "staged_submissions"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON)
    files_b64: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    created_ts: Mapped[float] = mapped_column(Float, index=True)


DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "dark",
    "tutorial_completed": False,
    "tutorial_progress": 0,
    "demo_mode": True,
    "mask_phone_numbers": True,
    "mask_personal_emails": True,
    "mask_names": True,
    "mask_financial_numbers": True,
    "community_default_mode": "anonymous",
    "community_retention_days": 90,
    "notify_relationships": True,
    "notify_contradictions": True,
    "ai_assist_enabled": True,
}


def get_setting(db: Session, key: str) -> Any:
    row = db.get(Setting, key)
    return row.value if row else DEFAULT_SETTINGS.get(key)


def set_setting(db: Session, key: str, value: Any) -> None:
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))


def all_settings(db: Session) -> dict[str, Any]:
    out = dict(DEFAULT_SETTINGS)
    for row in db.scalars(select(Setting)):
        out[row.key] = row.value
    return out
