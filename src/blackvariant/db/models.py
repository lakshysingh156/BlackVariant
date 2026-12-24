"""ORM models: projects, api_keys, traces, idempotency_keys, scenarios, runs.

All primary keys are application-generated UUIDv7 values. Payload columns are
JSONB. Foreign keys and check constraints are enforced by the database.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from blackvariant.db.base import Base, TimestampMixin
from blackvariant.ids import uuid7


class Project(TimestampMixin, Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint("char_length(name) > 0", name="name_not_empty"),
        CheckConstraint("slug ~ '^[a-z0-9][a-z0-9-]{1,58}$'", name="slug_format"),
        CheckConstraint(
            "monthly_budget_usd IS NULL OR monthly_budget_usd >= 0", name="monthly_budget_valid"
        ),
        CheckConstraint(
            "max_cost_per_run_usd IS NULL OR max_cost_per_run_usd >= 0",
            name="max_cost_per_run_valid",
        ),
        CheckConstraint(
            "retention_days IS NULL OR (retention_days >= 1 AND retention_days <= 3650)",
            name="retention_days_valid",
        ),
        CheckConstraint(
            "max_concurrent_runs IS NULL OR (max_concurrent_runs >= 1 "
            "AND max_concurrent_runs <= 1000)",
            name="max_concurrent_runs_valid",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(60), nullable=False, unique=True)
    kill_switch: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    monthly_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    max_cost_per_run_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    retention_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_concurrent_runs: Mapped[int | None] = mapped_column(Integer, nullable=True)

    api_keys: Mapped[list["ApiKey"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


class ApiKey(TimestampMixin, Base):
    __tablename__ = "api_keys"
    __table_args__ = (
        CheckConstraint("char_length(name) > 0", name="name_not_empty"),
        CheckConstraint("char_length(key_hash) = 64", name="hash_length"),
        Index("ix_api_keys_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped[Project] = relationship(back_populates="api_keys")


class Trace(TimestampMixin, Base):
    __tablename__ = "traces"
    __table_args__ = (
        CheckConstraint("schema_version >= 1", name="schema_version_positive"),
        CheckConstraint("status IN ('ok', 'error')", name="status_valid"),
        CheckConstraint("step_count >= 0", name="step_count_non_negative"),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        Index(
            "ix_traces_project_id_created_at_id",
            "project_id",
            "created_at",
            "id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    schema_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    agent_name: Mapped[str] = mapped_column(String(100), nullable=False)
    agent_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    step_count: Mapped[int] = mapped_column(Integer, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    final_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("project_id", "key", name="uq_idempotency_keys_project_id_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    trace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("traces.id", ondelete="SET NULL"), nullable=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("runs.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Scenario(TimestampMixin, Base):
    __tablename__ = "scenarios"
    __table_args__ = (
        CheckConstraint("char_length(name) > 0", name="name_not_empty"),
        CheckConstraint("latest_version >= 1", name="latest_version_positive"),
        Index("ix_scenarios_project_id_created_at_id", "project_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    latest_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    versions: Mapped[list["ScenarioVersion"]] = relationship(
        back_populates="scenario", cascade="all, delete-orphan"
    )


class ScenarioVersion(Base):
    __tablename__ = "scenario_versions"
    __table_args__ = (
        UniqueConstraint("scenario_id", "version", name="uq_scenario_versions_scenario_id_version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint("schema_version >= 1", name="schema_version_positive"),
        CheckConstraint("char_length(yaml) > 0", name="yaml_not_empty"),
        Index("ix_scenario_versions_scenario_id", "scenario_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("scenarios.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    source_trace_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("traces.id", ondelete="SET NULL"), nullable=True
    )
    yaml: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    scenario: Mapped[Scenario] = relationship(back_populates="versions")


class Candidate(TimestampMixin, Base):
    __tablename__ = "candidates"
    __table_args__ = (
        CheckConstraint("char_length(name) > 0", name="name_not_empty"),
        Index("ix_candidates_project_id_created_at_id", "project_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )


class Run(TimestampMixin, Base):
    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("schema_version >= 1", name="schema_version_positive"),
        CheckConstraint("char_length(name) > 0", name="name_not_empty"),
        CheckConstraint(
            "verdict IN ('pass', 'regression', 'flaky', 'improved')", name="verdict_valid"
        ),
        CheckConstraint("scenario_count >= 1", name="scenario_count_positive"),
        CheckConstraint("repeats >= 1", name="repeats_positive"),
        CheckConstraint(
            "pass_count >= 0 AND regression_count >= 0 "
            "AND flaky_count >= 0 AND improved_count >= 0",
            name="counts_non_negative",
        ),
        CheckConstraint(
            "pass_count + regression_count + flaky_count + improved_count = scenario_count",
            name="counts_match_scenarios",
        ),
        Index("ix_runs_project_id_created_at_id", "project_id", "created_at", "id"),
        Index("ix_runs_project_id_verdict", "project_id", "verdict"),
        Index("ix_runs_candidate_id", "candidate_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    candidate_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False
    )
    schema_version: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    scenario_count: Mapped[int] = mapped_column(Integer, nullable=False)
    repeats: Mapped[int] = mapped_column(Integer, nullable=False)
    pass_count: Mapped[int] = mapped_column(Integer, nullable=False)
    regression_count: Mapped[int] = mapped_column(Integer, nullable=False)
    flaky_count: Mapped[int] = mapped_column(Integer, nullable=False)
    improved_count: Mapped[int] = mapped_column(Integer, nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    candidate: Mapped[Candidate] = relationship()


class RunItem(TimestampMixin, Base):
    __tablename__ = "run_items"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "scenario_id",
            "variant",
            "repeat_index",
            name="uq_run_items_run_id_scenario_id_variant_repeat_index",
        ),
        CheckConstraint("variant IN ('baseline', 'candidate')", name="variant_valid"),
        CheckConstraint("status IN ('ok', 'error')", name="status_valid"),
        CheckConstraint("repeat_index >= 0", name="repeat_index_non_negative"),
        CheckConstraint("step_count >= 0", name="step_count_non_negative"),
        CheckConstraint("check_count >= 0", name="check_count_non_negative"),
        CheckConstraint("cost_usd IS NULL OR cost_usd >= 0", name="cost_usd_non_negative"),
        CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="latency_ms_non_negative"),
        Index("ix_run_items_run_id", "run_id"),
        Index("ix_run_items_scenario_id", "scenario_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("scenarios.id", ondelete="CASCADE"), nullable=False
    )
    variant: Mapped[str] = mapped_column(String(16), nullable=False)
    repeat_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    step_count: Mapped[int] = mapped_column(Integer, nullable=False)
    check_count: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 6), nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    checks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    flags: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )


class RunStep(TimestampMixin, Base):
    __tablename__ = "steps"
    __table_args__ = (
        UniqueConstraint("run_item_id", "step_index", name="uq_steps_run_item_id_step_index"),
        CheckConstraint("step_index >= 0", name="step_index_non_negative"),
        CheckConstraint("type IN ('model_call', 'tool_call')", name="type_valid"),
        Index("ix_steps_run_item_id", "run_item_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    run_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("run_items.id", ondelete="CASCADE"), nullable=False
    )
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)


class Verdict(TimestampMixin, Base):
    __tablename__ = "verdicts"
    __table_args__ = (
        UniqueConstraint("run_id", "scenario_id", name="uq_verdicts_run_id_scenario_id"),
        CheckConstraint(
            "verdict IN ('pass', 'regression', 'flaky', 'improved')", name="verdict_valid"
        ),
        CheckConstraint("scenario_version >= 1", name="scenario_version_positive"),
        CheckConstraint("repeats >= 1", name="repeats_positive"),
        CheckConstraint(
            "baseline_passed >= 0 AND baseline_passed <= repeats", name="baseline_passed_range"
        ),
        CheckConstraint(
            "candidate_passed >= 0 AND candidate_passed <= repeats", name="candidate_passed_range"
        ),
        CheckConstraint(
            "baseline_pass_rate >= 0 AND baseline_pass_rate <= 1", name="baseline_pass_rate_range"
        ),
        CheckConstraint(
            "candidate_pass_rate >= 0 AND candidate_pass_rate <= 1",
            name="candidate_pass_rate_range",
        ),
        CheckConstraint(
            "flakiness_score >= 0 AND flakiness_score <= 1", name="flakiness_score_range"
        ),
        CheckConstraint("noise_margin >= 0", name="noise_margin_non_negative"),
        CheckConstraint("char_length(scenario_name) > 0", name="scenario_name_not_empty"),
        CheckConstraint("char_length(reason) > 0", name="reason_not_empty"),
        Index("ix_verdicts_run_id", "run_id"),
        Index("ix_verdicts_scenario_id_created_at_id", "scenario_id", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("scenarios.id", ondelete="CASCADE"), nullable=False
    )
    scenario_name: Mapped[str] = mapped_column(String(200), nullable=False)
    scenario_version: Mapped[int] = mapped_column(Integer, nullable=False)
    verdict: Mapped[str] = mapped_column(String(16), nullable=False)
    repeats: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_passed: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_passed: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_pass_rate: Mapped[float] = mapped_column(Float, nullable=False)
    candidate_pass_rate: Mapped[float] = mapped_column(Float, nullable=False)
    flakiness_score: Mapped[float] = mapped_column(Float, nullable=False)
    noise_margin: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("char_length(email) > 0 AND email = lower(email)", name="email_normalized"),
        CheckConstraint("char_length(name) > 0", name="name_not_empty"),
        CheckConstraint("char_length(password_hash) > 0", name="password_hash_not_empty"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    oauth_identities: Mapped[list["OAuthIdentity"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class OAuthIdentity(TimestampMixin, Base):
    __tablename__ = "oauth_identities"
    __table_args__ = (
        CheckConstraint("provider IN ('google', 'github')", name="provider_valid"),
        CheckConstraint("char_length(subject) > 0", name="subject_not_empty"),
        UniqueConstraint("provider", "subject", name="uq_oauth_identities_provider_subject"),
        UniqueConstraint("user_id", "provider", name="uq_oauth_identities_user_provider"),
        Index("ix_oauth_identities_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)

    user: Mapped[User] = relationship(back_populates="oauth_identities")


class ProjectMember(TimestampMixin, Base):
    __tablename__ = "project_members"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'member', 'viewer')", name="role_valid"),
        Index("ix_project_members_user_id", "user_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)


class UserSession(TimestampMixin, Base):
    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("char_length(token_hash) = 64", name="token_hash_length"),
        CheckConstraint("char_length(csrf_token) >= 32", name="csrf_token_length"),
        Index("ix_sessions_user_id", "user_id"),
        Index("ix_sessions_expires_at", "expires_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    csrf_token: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint("actor_type IN ('user', 'api_key', 'system')", name="actor_type_valid"),
        CheckConstraint("char_length(action) > 0", name="action_not_empty"),
        Index("ix_audit_events_project_id_created_at_id", "project_id", "created_at", "id"),
        Index("ix_audit_events_actor_user_id", "actor_user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    actor_type: Mapped[str] = mapped_column(String(16), nullable=False)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    actor_api_key_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("api_keys.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ProviderSecret(TimestampMixin, Base):
    __tablename__ = "provider_secrets"
    __table_args__ = (
        UniqueConstraint("project_id", "provider", name="uq_provider_secrets_project_id_provider"),
        CheckConstraint("provider IN ('anthropic', 'openai')", name="provider_valid"),
        CheckConstraint("char_length(label) > 0", name="label_not_empty"),
        CheckConstraint("char_length(nonce) > 0", name="nonce_not_empty"),
        CheckConstraint("char_length(ciphertext) > 0", name="ciphertext_not_empty"),
        CheckConstraint("key_version >= 1", name="key_version_positive"),
        Index("ix_provider_secrets_project_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    nonce: Mapped[str] = mapped_column(String(64), nullable=False)
    ciphertext: Mapped[str] = mapped_column(Text, nullable=False)
    key_version: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
