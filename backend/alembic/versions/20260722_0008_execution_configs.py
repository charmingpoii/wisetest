"""Add executable rule/skill configuration snapshots.

Revision ID: 20260722_0008
Revises: 20260721_0007
"""
from alembic import op
import sqlalchemy as sa

revision = "20260722_0008"
down_revision = "20260721_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("test_case_rule_templates", sa.Column("execution_config", sa.JSON(), nullable=True))
    op.add_column("test_case_rule_templates", sa.Column("config_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("test_case_skills", sa.Column("execution_config", sa.JSON(), nullable=True))
    op.add_column("test_case_skills", sa.Column("config_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("test_case_outlines", sa.Column("skill_bindings", sa.JSON(), nullable=True))
    op.add_column("test_case_generation_runs", sa.Column("effective_config", sa.JSON(), nullable=True))
    op.add_column("test_case_generation_runs", sa.Column("scene_skill_snapshots", sa.JSON(), nullable=True))
    op.add_column("test_case_generation_runs", sa.Column("count_diagnostics", sa.JSON(), nullable=True))


def downgrade() -> None:
    for table, column in (("test_case_generation_runs", "count_diagnostics"), ("test_case_generation_runs", "scene_skill_snapshots"), ("test_case_generation_runs", "effective_config"), ("test_case_outlines", "skill_bindings"), ("test_case_skills", "config_version"), ("test_case_skills", "execution_config"), ("test_case_rule_templates", "config_version"), ("test_case_rule_templates", "execution_config")):
        op.drop_column(table, column)
