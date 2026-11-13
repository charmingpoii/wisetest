"""Add isolated API automation execution records."""
from alembic import op
import sqlalchemy as sa


revision = "20260917_0016"
down_revision = "20260910_0015"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "auto_test_executions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("auto_test_projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.Integer(), sa.ForeignKey("auto_test_generation_versions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("environment_profile_id", sa.Integer(), sa.ForeignKey("ui_test_environment_profiles.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("aggregate", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("artifact_path", sa.String(1000)),
        sa.Column("error_category", sa.String(80)),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("finished_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_auto_test_executions_id", "auto_test_executions", ["id"])
    op.create_index("ix_auto_test_executions_project_id", "auto_test_executions", ["project_id"])
    op.create_index("ix_auto_test_executions_version_id", "auto_test_executions", ["version_id"])
    op.create_index("ix_auto_test_executions_environment_profile_id", "auto_test_executions", ["environment_profile_id"])
    op.create_index("ix_auto_test_executions_status", "auto_test_executions", ["status"])
    op.create_index("idx_auto_test_execution_project_created", "auto_test_executions", ["project_id", "created_at"])
    op.create_index("idx_auto_test_execution_version_status", "auto_test_executions", ["version_id", "status"])


def downgrade():
    op.drop_table("auto_test_executions")
