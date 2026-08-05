"""Add test skill visibility and access indexes.

Revision ID: 20260717_0004
Revises: 20260716_0003
"""
from alembic import op
import sqlalchemy as sa


revision = "20260717_0004"
down_revision = "20260716_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("test_case_skills")}
    if "visibility" not in columns:
        op.add_column(
            "test_case_skills",
            sa.Column("visibility", sa.String(20), nullable=False, server_default="private"),
        )
    op.execute(
        "UPDATE test_case_skills SET visibility = "
        "CASE WHEN is_system = true THEN 'system' ELSE 'public' END"
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_test_case_skills_visibility ON test_case_skills (visibility)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_test_case_skills_active_visibility "
        "ON test_case_skills (is_active, visibility)"
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_test_case_skills_created_by ON test_case_skills (created_by)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_test_case_skills_created_by")
    op.execute("DROP INDEX IF EXISTS idx_test_case_skills_active_visibility")
    op.execute("DROP INDEX IF EXISTS idx_test_case_skills_visibility")
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("test_case_skills")}
    if "visibility" in columns:
        op.drop_column("test_case_skills", "visibility")
