"""Add UI test scenario revisions and lifecycle archives.

Revision ID: 20260824_0014
Revises: 20260820_0013
"""
from alembic import op
import sqlalchemy as sa


revision = "20260824_0014"
down_revision = "20260820_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "ui_test_scenarios",
        sa.Column("revision", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.add_column("ui_test_scenarios", sa.Column("archived_by", sa.Integer(), nullable=True))
    op.add_column("ui_test_scenarios", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(
        "fk_ui_test_scenarios_archived_by",
        "ui_test_scenarios",
        "users",
        ["archived_by"],
        ["id"],
    )
    op.create_index("idx_ui_test_scenarios_archived_at", "ui_test_scenarios", ["archived_at"])

    op.add_column(
        "ui_test_cases",
        sa.Column("scenario_revision", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.create_index(
        "idx_ui_test_cases_scenario_revision",
        "ui_test_cases",
        ["scenario_id", "scenario_revision"],
    )

    op.add_column("ui_test_schedules", sa.Column("archived_by", sa.Integer(), nullable=True))
    op.add_column("ui_test_schedules", sa.Column("archived_at", sa.DateTime(), nullable=True))
    op.create_foreign_key(
        "fk_ui_test_schedules_archived_by",
        "ui_test_schedules",
        "users",
        ["archived_by"],
        ["id"],
    )
    op.create_index("idx_ui_test_schedules_archived_at", "ui_test_schedules", ["archived_at"])


def downgrade() -> None:
    op.drop_index("idx_ui_test_schedules_archived_at", table_name="ui_test_schedules")
    op.drop_constraint("fk_ui_test_schedules_archived_by", "ui_test_schedules", type_="foreignkey")
    op.drop_column("ui_test_schedules", "archived_at")
    op.drop_column("ui_test_schedules", "archived_by")

    op.drop_index("idx_ui_test_cases_scenario_revision", table_name="ui_test_cases")
    op.drop_column("ui_test_cases", "scenario_revision")

    op.drop_index("idx_ui_test_scenarios_archived_at", table_name="ui_test_scenarios")
    op.drop_constraint("fk_ui_test_scenarios_archived_by", "ui_test_scenarios", type_="foreignkey")
    op.drop_column("ui_test_scenarios", "archived_at")
    op.drop_column("ui_test_scenarios", "archived_by")
    op.drop_column("ui_test_scenarios", "revision")
