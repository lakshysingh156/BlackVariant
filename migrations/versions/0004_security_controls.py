"""users, memberships, sessions, audit events, provider secrets and project controls

Revision ID: 0004_security_controls
Revises: 0003_runs
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_security_controls"
down_revision: str | None = "0003_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    op.add_column(
        "projects",
        sa.Column("kill_switch", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column("projects", sa.Column("monthly_budget_usd", sa.Numeric(12, 2), nullable=True))
    op.add_column("projects", sa.Column("max_cost_per_run_usd", sa.Numeric(12, 2), nullable=True))
    op.add_column("projects", sa.Column("retention_days", sa.Integer(), nullable=True))
    op.add_column("projects", sa.Column("max_concurrent_runs", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_projects_monthly_budget_valid",
        "projects",
        "monthly_budget_usd IS NULL OR monthly_budget_usd >= 0",
    )
    op.create_check_constraint(
        "ck_projects_max_cost_per_run_valid",
        "projects",
        "max_cost_per_run_usd IS NULL OR max_cost_per_run_usd >= 0",
    )
    op.create_check_constraint(
        "ck_projects_retention_days_valid",
        "projects",
        "retention_days IS NULL OR (retention_days >= 1 AND retention_days <= 3650)",
    )
    op.create_check_constraint(
        "ck_projects_max_concurrent_runs_valid",
        "projects",
        "max_concurrent_runs IS NULL OR (max_concurrent_runs >= 1 AND max_concurrent_runs <= 1000)",
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "char_length(email) > 0 AND email = lower(email)",
            name="ck_users_email_normalized",
        ),
        sa.CheckConstraint("char_length(name) > 0", name="ck_users_name_not_empty"),
        sa.CheckConstraint(
            "char_length(password_hash) > 0", name="ck_users_password_hash_not_empty"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )

    op.create_table(
        "project_members",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        *_timestamps(),
        sa.CheckConstraint(
            "role IN ('owner', 'member', 'viewer')", name="ck_project_members_role_valid"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_project_members_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_project_members_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("project_id", "user_id", name="pk_project_members"),
    )
    op.create_index("ix_project_members_user_id", "project_members", ["user_id"], unique=False)

    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("char_length(token_hash) = 64", name="ck_sessions_token_hash_length"),
        sa.CheckConstraint("char_length(csrf_token) >= 32", name="ck_sessions_csrf_token_length"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_sessions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_sessions_token_hash"),
    )
    op.create_index("ix_sessions_user_id", "sessions", ["user_id"], unique=False)
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"], unique=False)

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=True),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_api_key_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=True),
        sa.Column("target_id", sa.String(length=100), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actor_type IN ('user', 'api_key', 'system')",
            name="ck_audit_events_actor_type_valid",
        ),
        sa.CheckConstraint("char_length(action) > 0", name="ck_audit_events_action_not_empty"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_audit_events_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name="fk_audit_events_actor_user_id_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["actor_api_key_id"],
            ["api_keys.id"],
            name="fk_audit_events_actor_api_key_id_api_keys",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_events"),
    )
    op.create_index(
        "ix_audit_events_project_id_created_at_id",
        "audit_events",
        ["project_id", "created_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_audit_events_actor_user_id", "audit_events", ["actor_user_id"], unique=False
    )

    op.create_table(
        "provider_secrets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("label", sa.String(length=100), nullable=False),
        sa.Column("nonce", sa.String(length=64), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.Column("key_version", sa.SmallInteger(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        *_timestamps(),
        sa.UniqueConstraint(
            "project_id", "provider", name="uq_provider_secrets_project_id_provider"
        ),
        sa.CheckConstraint(
            "provider IN ('anthropic', 'openai')", name="ck_provider_secrets_provider_valid"
        ),
        sa.CheckConstraint("char_length(label) > 0", name="ck_provider_secrets_label_not_empty"),
        sa.CheckConstraint("char_length(nonce) > 0", name="ck_provider_secrets_nonce_not_empty"),
        sa.CheckConstraint(
            "char_length(ciphertext) > 0", name="ck_provider_secrets_ciphertext_not_empty"
        ),
        sa.CheckConstraint("key_version >= 1", name="ck_provider_secrets_key_version_positive"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_provider_secrets_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_provider_secrets_created_by_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_provider_secrets"),
    )
    op.create_index(
        "ix_provider_secrets_project_id", "provider_secrets", ["project_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index("ix_provider_secrets_project_id", table_name="provider_secrets")
    op.drop_table("provider_secrets")
    op.drop_index("ix_audit_events_actor_user_id", table_name="audit_events")
    op.drop_index("ix_audit_events_project_id_created_at_id", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_index("ix_sessions_expires_at", table_name="sessions")
    op.drop_index("ix_sessions_user_id", table_name="sessions")
    op.drop_table("sessions")
    op.drop_index("ix_project_members_user_id", table_name="project_members")
    op.drop_table("project_members")
    op.drop_table("users")

    op.drop_constraint("ck_projects_max_concurrent_runs_valid", "projects", type_="check")
    op.drop_constraint("ck_projects_retention_days_valid", "projects", type_="check")
    op.drop_constraint("ck_projects_max_cost_per_run_valid", "projects", type_="check")
    op.drop_constraint("ck_projects_monthly_budget_valid", "projects", type_="check")
    op.drop_column("projects", "max_concurrent_runs")
    op.drop_column("projects", "retention_days")
    op.drop_column("projects", "max_cost_per_run_usd")
    op.drop_column("projects", "monthly_budget_usd")
    op.drop_column("projects", "kill_switch")
