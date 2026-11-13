"""Add API automation schedules."""

from alembic import op
import sqlalchemy as sa


revision = "20260921_0018"
down_revision = "20260917_0017"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "auto_test_schedules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("auto_test_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.Integer(), sa.ForeignKey("auto_test_generation_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("environment_profile_id", sa.Integer(), sa.ForeignKey("ui_test_environment_profiles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("schedule", sa.String(255), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("timezone", sa.String(80), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("archived_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_auto_test_schedules_id", "auto_test_schedules", ["id"])
    op.create_index("ix_auto_test_schedules_project_id", "auto_test_schedules", ["project_id"])
    op.create_index("ix_auto_test_schedules_version_id", "auto_test_schedules", ["version_id"])
    op.create_index("ix_auto_test_schedules_environment_profile_id", "auto_test_schedules", ["environment_profile_id"])
    op.create_index("ix_auto_test_schedules_next_run_at", "auto_test_schedules", ["next_run_at"])
    op.create_index("ix_auto_test_schedules_archived_at", "auto_test_schedules", ["archived_at"])
    op.create_index("idx_auto_test_schedule_due", "auto_test_schedules", ["enabled", "next_run_at"])
    op.create_index("idx_auto_test_schedule_project_created", "auto_test_schedules", ["project_id", "created_at"])
    op.add_column("auto_test_executions", sa.Column("schedule_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_auto_test_executions_schedule_id",
        "auto_test_executions",
        "auto_test_schedules",
        ["schedule_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_auto_test_executions_schedule_id", "auto_test_executions", ["schedule_id"])


def downgrade():
    op.drop_index("ix_auto_test_executions_schedule_id", table_name="auto_test_executions")
    op.drop_constraint("fk_auto_test_executions_schedule_id", "auto_test_executions", type_="foreignkey")
    op.drop_column("auto_test_executions", "schedule_id")
    op.drop_table("auto_test_schedules")
