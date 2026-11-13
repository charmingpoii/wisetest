"""Link scheduled UI runs to their schedule.

Revision ID: 20260817_0012
Revises: 20260814_0011
"""
from alembic import op
import sqlalchemy as sa


revision = "20260817_0012"
down_revision = "20260814_0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ui_test_execution_tasks", sa.Column("schedule_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_ui_test_execution_tasks_schedule_id",
        "ui_test_execution_tasks",
        "ui_test_schedules",
        ["schedule_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("idx_ui_test_execution_tasks_schedule", "ui_test_execution_tasks", ["schedule_id"])


def downgrade() -> None:
    op.drop_index("idx_ui_test_execution_tasks_schedule", table_name="ui_test_execution_tasks")
    op.drop_constraint("fk_ui_test_execution_tasks_schedule_id", "ui_test_execution_tasks", type_="foreignkey")
    op.drop_column("ui_test_execution_tasks", "schedule_id")
