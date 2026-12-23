"""candidates, runs, run items, steps and verdicts

Revision ID: 0003_runs
Revises: 0002_scenarios
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_runs"
down_revision: str | None = "0002_scenarios"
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
    op.create_table(
        "candidates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        *_timestamps(),
        sa.CheckConstraint("char_length(name) > 0", name="ck_candidates_name_not_empty"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_candidates_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_candidates"),
    )
    op.create_index(
        "ix_candidates_project_id_created_at_id",
        "candidates",
        ["project_id", "created_at", "id"],
        unique=False,
    )

    op.create_table(
        "runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("candidate_id", sa.Uuid(), nullable=False),
        sa.Column("schema_version", sa.SmallInteger(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("verdict", sa.String(length=16), nullable=False),
        sa.Column("scenario_count", sa.Integer(), nullable=False),
        sa.Column("repeats", sa.Integer(), nullable=False),
        sa.Column("pass_count", sa.Integer(), nullable=False),
        sa.Column("regression_count", sa.Integer(), nullable=False),
        sa.Column("flaky_count", sa.Integer(), nullable=False),
        sa.Column("improved_count", sa.Integer(), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        *_timestamps(),
        sa.CheckConstraint("schema_version >= 1", name="ck_runs_schema_version_positive"),
        sa.CheckConstraint("char_length(name) > 0", name="ck_runs_name_not_empty"),
        sa.CheckConstraint(
            "verdict IN ('pass', 'regression', 'flaky', 'improved')",
            name="ck_runs_verdict_valid",
        ),
        sa.CheckConstraint("scenario_count >= 1", name="ck_runs_scenario_count_positive"),
        sa.CheckConstraint("repeats >= 1", name="ck_runs_repeats_positive"),
        sa.CheckConstraint(
            "pass_count >= 0 AND regression_count >= 0 "
            "AND flaky_count >= 0 AND improved_count >= 0",
            name="ck_runs_counts_non_negative",
        ),
        sa.CheckConstraint(
            "pass_count + regression_count + flaky_count + improved_count = scenario_count",
            name="ck_runs_counts_match_scenarios",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_runs_project_id_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"],
            ["candidates.id"],
            name="fk_runs_candidate_id_candidates",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_runs"),
    )
    op.create_index(
        "ix_runs_project_id_created_at_id",
        "runs",
        ["project_id", "created_at", "id"],
        unique=False,
    )
    op.create_index("ix_runs_project_id_verdict", "runs", ["project_id", "verdict"], unique=False)
    op.create_index("ix_runs_candidate_id", "runs", ["candidate_id"], unique=False)

    op.create_table(
        "run_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("variant", sa.String(length=16), nullable=False),
        sa.Column("repeat_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("final_answer", sa.Text(), nullable=True),
        sa.Column("step_count", sa.Integer(), nullable=False),
        sa.Column("check_count", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(precision=14, scale=6), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column(
            "checks",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "flags",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        *_timestamps(),
        sa.UniqueConstraint(
            "run_id",
            "scenario_id",
            "variant",
            "repeat_index",
            name="uq_run_items_run_id_scenario_id_variant_repeat_index",
        ),
        sa.CheckConstraint(
            "variant IN ('baseline', 'candidate')", name="ck_run_items_variant_valid"
        ),
        sa.CheckConstraint("status IN ('ok', 'error')", name="ck_run_items_status_valid"),
        sa.CheckConstraint("repeat_index >= 0", name="ck_run_items_repeat_index_non_negative"),
        sa.CheckConstraint("step_count >= 0", name="ck_run_items_step_count_non_negative"),
        sa.CheckConstraint("check_count >= 0", name="ck_run_items_check_count_non_negative"),
        sa.CheckConstraint(
            "cost_usd IS NULL OR cost_usd >= 0", name="ck_run_items_cost_usd_non_negative"
        ),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0", name="ck_run_items_latency_ms_non_negative"
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["runs.id"],
            name="fk_run_items_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            ["scenarios.id"],
            name="fk_run_items_scenario_id_scenarios",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_run_items"),
    )
    op.create_index("ix_run_items_run_id", "run_items", ["run_id"], unique=False)
    op.create_index("ix_run_items_scenario_id", "run_items", ["scenario_id"], unique=False)

    op.create_table(
        "steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_item_id", sa.Uuid(), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=16), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("run_item_id", "step_index", name="uq_steps_run_item_id_step_index"),
        sa.CheckConstraint("step_index >= 0", name="ck_steps_step_index_non_negative"),
        sa.CheckConstraint("type IN ('model_call', 'tool_call')", name="ck_steps_type_valid"),
        sa.ForeignKeyConstraint(
            ["run_item_id"],
            ["run_items.id"],
            name="fk_steps_run_item_id_run_items",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_steps"),
    )
    op.create_index("ix_steps_run_item_id", "steps", ["run_item_id"], unique=False)

    op.create_table(
        "verdicts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_name", sa.String(length=200), nullable=False),
        sa.Column("scenario_version", sa.Integer(), nullable=False),
        sa.Column("verdict", sa.String(length=16), nullable=False),
        sa.Column("repeats", sa.Integer(), nullable=False),
        sa.Column("baseline_passed", sa.Integer(), nullable=False),
        sa.Column("candidate_passed", sa.Integer(), nullable=False),
        sa.Column("baseline_pass_rate", sa.Float(), nullable=False),
        sa.Column("candidate_pass_rate", sa.Float(), nullable=False),
        sa.Column("flakiness_score", sa.Float(), nullable=False),
        sa.Column("noise_margin", sa.Float(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("run_id", "scenario_id", name="uq_verdicts_run_id_scenario_id"),
        sa.CheckConstraint(
            "verdict IN ('pass', 'regression', 'flaky', 'improved')",
            name="ck_verdicts_verdict_valid",
        ),
        sa.CheckConstraint("scenario_version >= 1", name="ck_verdicts_scenario_version_positive"),
        sa.CheckConstraint("repeats >= 1", name="ck_verdicts_repeats_positive"),
        sa.CheckConstraint(
            "baseline_passed >= 0 AND baseline_passed <= repeats",
            name="ck_verdicts_baseline_passed_range",
        ),
        sa.CheckConstraint(
            "candidate_passed >= 0 AND candidate_passed <= repeats",
            name="ck_verdicts_candidate_passed_range",
        ),
        sa.CheckConstraint(
            "baseline_pass_rate >= 0 AND baseline_pass_rate <= 1",
            name="ck_verdicts_baseline_pass_rate_range",
        ),
        sa.CheckConstraint(
            "candidate_pass_rate >= 0 AND candidate_pass_rate <= 1",
            name="ck_verdicts_candidate_pass_rate_range",
        ),
        sa.CheckConstraint(
            "flakiness_score >= 0 AND flakiness_score <= 1",
            name="ck_verdicts_flakiness_score_range",
        ),
        sa.CheckConstraint("noise_margin >= 0", name="ck_verdicts_noise_margin_non_negative"),
        sa.CheckConstraint(
            "char_length(scenario_name) > 0", name="ck_verdicts_scenario_name_not_empty"
        ),
        sa.CheckConstraint("char_length(reason) > 0", name="ck_verdicts_reason_not_empty"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["runs.id"],
            name="fk_verdicts_run_id_runs",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            ["scenarios.id"],
            name="fk_verdicts_scenario_id_scenarios",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_verdicts"),
    )
    op.create_index("ix_verdicts_run_id", "verdicts", ["run_id"], unique=False)
    op.create_index(
        "ix_verdicts_scenario_id_created_at_id",
        "verdicts",
        ["scenario_id", "created_at", "id"],
        unique=False,
    )

    op.add_column("idempotency_keys", sa.Column("run_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_idempotency_keys_run_id_runs",
        "idempotency_keys",
        "runs",
        ["run_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_idempotency_keys_run_id_runs", "idempotency_keys", type_="foreignkey")
    op.drop_column("idempotency_keys", "run_id")

    op.drop_index("ix_verdicts_scenario_id_created_at_id", table_name="verdicts")
    op.drop_index("ix_verdicts_run_id", table_name="verdicts")
    op.drop_table("verdicts")
    op.drop_index("ix_steps_run_item_id", table_name="steps")
    op.drop_table("steps")
    op.drop_index("ix_run_items_scenario_id", table_name="run_items")
    op.drop_index("ix_run_items_run_id", table_name="run_items")
    op.drop_table("run_items")
    op.drop_index("ix_runs_candidate_id", table_name="runs")
    op.drop_index("ix_runs_project_id_verdict", table_name="runs")
    op.drop_index("ix_runs_project_id_created_at_id", table_name="runs")
    op.drop_table("runs")
    op.drop_index("ix_candidates_project_id_created_at_id", table_name="candidates")
    op.drop_table("candidates")
