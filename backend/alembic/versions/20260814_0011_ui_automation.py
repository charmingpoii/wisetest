"""Add URL + natural-language UI automation entities.

Revision ID: 20260814_0011
Revises: 20260728_0010
"""
from alembic import op
import sqlalchemy as sa


revision = "20260814_0011"
down_revision = "20260728_0010"
branch_labels = None
depends_on = None


def _json(nullable=False, default=None):
    column = sa.Column(sa.JSON(), nullable=nullable)
    if default is not None:
        column.server_default = sa.text("'[]'" if default == "list" else "'{}'")
    return column


def upgrade() -> None:
    op.create_table(
        "ui_test_scenarios",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("url", sa.String(2000), nullable=False),
        sa.Column("scenario_description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="draft"),
        sa.Column("environment", sa.JSON(), nullable=False),
        sa.Column("auth_reference", sa.String(255), nullable=True),
        sa.Column("recipients", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_ui_test_scenarios_created_by", "ui_test_scenarios", ["created_by"])
    op.create_index("idx_ui_test_scenarios_status", "ui_test_scenarios", ["status"])

    op.create_table(
        "ui_test_cases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scenario_id", sa.Integer(), sa.ForeignKey("ui_test_scenarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("ordinal", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(40), nullable=False, server_default="draft"),
        sa.Column("approved_version_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_ui_test_cases_scenario_ordinal", "ui_test_cases", ["scenario_id", "ordinal"])

    op.create_table(
        "ui_test_case_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_id", sa.Integer(), sa.ForeignKey("ui_test_cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="review_pending"),
        sa.Column("manifest", sa.JSON(), nullable=False),
        sa.Column("source_code", sa.Text(), nullable=False),
        sa.Column("schema_version", sa.String(30), nullable=False, server_default="1"),
        sa.Column("source_hash", sa.String(64), nullable=True),
        sa.Column("generator", sa.String(100), nullable=True),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column("validation_results", sa.JSON(), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("case_id", "version_number", name="uq_ui_test_case_version"),
    )

    op.create_table(
        "ui_test_checkpoints",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_version_id", sa.Integer(), sa.ForeignKey("ui_test_case_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("assertion_type", sa.String(30), nullable=False, server_default="screenshot"),
        sa.Column("expected", sa.Text(), nullable=True),
        sa.Column("mask", sa.JSON(), nullable=False),
        sa.Column("wait_strategy", sa.JSON(), nullable=False),
        sa.Column("pixel_threshold", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("semantic_prompt", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_ui_test_checkpoints_version", "ui_test_checkpoints", ["case_version_id"])

    op.create_table(
        "ui_test_baselines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_version_id", sa.Integer(), sa.ForeignKey("ui_test_case_versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("checkpoint_id", sa.Integer(), sa.ForeignKey("ui_test_checkpoints.id", ondelete="CASCADE"), nullable=False),
        sa.Column("viewport", sa.JSON(), nullable=False),
        sa.Column("locale", sa.String(30), nullable=False, server_default="zh-CN"),
        sa.Column("timezone", sa.String(80), nullable=False, server_default="Asia/Shanghai"),
        sa.Column("browser_fingerprint", sa.String(255), nullable=False, server_default="chromium"),
        sa.Column("artifact_path", sa.String(1000), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("approved_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "ui_test_execution_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scenario_id", sa.Integer(), sa.ForeignKey("ui_test_scenarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("case_version_ids", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="queued"),
        sa.Column("trigger", sa.String(30), nullable=False, server_default="manual"),
        sa.Column("schedule", sa.String(255), nullable=True),
        sa.Column("runner_config", sa.JSON(), nullable=False),
        sa.Column("aggregate", sa.JSON(), nullable=False),
        sa.Column("report_path", sa.String(1000), nullable=True),
        sa.Column("report_url", sa.String(1000), nullable=True),
        sa.Column("notification_status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_ui_test_execution_tasks_scenario", "ui_test_execution_tasks", ["scenario_id"])

    op.create_table(
        "ui_test_schedules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scenario_id", sa.Integer(), sa.ForeignKey("ui_test_scenarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("case_version_ids", sa.JSON(), nullable=False),
        sa.Column("schedule", sa.String(255), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=True),
        sa.Column("timezone", sa.String(80), nullable=False, server_default="Asia/Shanghai"),
        sa.Column("recipients", sa.JSON(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_ui_test_schedules_next_run", "ui_test_schedules", ["next_run_at"])

    op.create_table(
        "ui_test_case_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("ui_test_execution_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("case_version_id", sa.Integer(), sa.ForeignKey("ui_test_case_versions.id"), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="queued"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_category", sa.String(50), nullable=True),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("artifact_path", sa.String(1000), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
    )
    op.create_index("idx_ui_test_case_runs_task", "ui_test_case_runs", ["task_id"])

    op.create_table(
        "ui_test_artifacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("ui_test_execution_tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("case_run_id", sa.Integer(), sa.ForeignKey("ui_test_case_runs.id", ondelete="CASCADE"), nullable=True),
        sa.Column("artifact_type", sa.String(40), nullable=False),
        sa.Column("path", sa.String(1000), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("content_type", sa.String(255), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )

    op.create_table(
        "ui_test_notification_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_id", sa.Integer(), sa.ForeignKey("ui_test_execution_tasks.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("recipient_hash", sa.String(64), nullable=False),
        sa.Column("recipients", sa.JSON(), nullable=False),
        sa.Column("template_version", sa.String(30), nullable=False, server_default="1"),
        sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("ui_test_notification_outbox")
    op.drop_table("ui_test_artifacts")
    op.drop_index("idx_ui_test_case_runs_task", table_name="ui_test_case_runs")
    op.drop_table("ui_test_case_runs")
    op.drop_index("idx_ui_test_schedules_next_run", table_name="ui_test_schedules")
    op.drop_table("ui_test_schedules")
    op.drop_index("idx_ui_test_execution_tasks_scenario", table_name="ui_test_execution_tasks")
    op.drop_table("ui_test_execution_tasks")
    op.drop_table("ui_test_baselines")
    op.drop_index("idx_ui_test_checkpoints_version", table_name="ui_test_checkpoints")
    op.drop_table("ui_test_checkpoints")
    op.drop_table("ui_test_case_versions")
    op.drop_index("idx_ui_test_cases_scenario_ordinal", table_name="ui_test_cases")
    op.drop_table("ui_test_cases")
    op.drop_index("idx_ui_test_scenarios_status", table_name="ui_test_scenarios")
    op.drop_index("idx_ui_test_scenarios_created_by", table_name="ui_test_scenarios")
    op.drop_table("ui_test_scenarios")
