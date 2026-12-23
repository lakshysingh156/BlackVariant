"""scenarios and immutable scenario versions

Revision ID: 0002_scenarios
Revises: 0001_initial
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_scenarios"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "scenarios",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "tags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("latest_version", sa.Integer(), nullable=False),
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
        sa.CheckConstraint("char_length(name) > 0", name="ck_scenarios_name_not_empty"),
        sa.CheckConstraint("latest_version >= 1", name="ck_scenarios_latest_version_positive"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_scenarios_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_scenarios"),
    )
    op.create_index(
        "ix_scenarios_project_id_created_at_id",
        "scenarios",
        ["project_id", "created_at", "id"],
        unique=False,
    )
    op.create_table(
        "scenario_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("schema_version", sa.SmallInteger(), nullable=False),
        sa.Column("source_trace_id", sa.Uuid(), nullable=True),
        sa.Column("yaml", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name="ck_scenario_versions_version_positive"),
        sa.CheckConstraint(
            "schema_version >= 1", name="ck_scenario_versions_schema_version_positive"
        ),
        sa.CheckConstraint("char_length(yaml) > 0", name="ck_scenario_versions_yaml_not_empty"),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            ["scenarios.id"],
            name="fk_scenario_versions_scenario_id_scenarios",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_trace_id"],
            ["traces.id"],
            name="fk_scenario_versions_source_trace_id_traces",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_scenario_versions"),
        sa.UniqueConstraint(
            "scenario_id", "version", name="uq_scenario_versions_scenario_id_version"
        ),
    )
    op.create_index(
        "ix_scenario_versions_scenario_id",
        "scenario_versions",
        ["scenario_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_scenario_versions_scenario_id", table_name="scenario_versions")
    op.drop_table("scenario_versions")
    op.drop_index("ix_scenarios_project_id_created_at_id", table_name="scenarios")
    op.drop_table("scenarios")
