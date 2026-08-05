"""Replace auto-test reports with versioned script projects.

Revision ID: 20260717_0005
Revises: 20260717_0004
"""
from alembic import op
import sqlalchemy as sa

from app.db.models import AutoTestGenerationVersion, AutoTestProject


revision = "20260717_0005"
down_revision = "20260717_0004"
branch_labels = None
depends_on = None


def _add_purpose(table_name: str) -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns(table_name)}
    if "purpose" not in columns:
        op.add_column(
            table_name,
            sa.Column("purpose", sa.String(30), nullable=False, server_default="testcase"),
        )


def upgrade() -> None:
    bind = op.get_bind()
    _add_purpose("test_case_rule_templates")
    _add_purpose("test_case_skills")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_rule_templates_active_purpose "
        "ON test_case_rule_templates (is_active, purpose)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_test_case_skills_active_purpose "
        "ON test_case_skills (is_active, purpose)"
    )

    tables = set(sa.inspect(bind).get_table_names())
    if "auto_test_reports" in tables:
        op.drop_table("auto_test_reports")
    AutoTestProject.__table__.create(bind=bind, checkfirst=True)
    AutoTestGenerationVersion.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    AutoTestGenerationVersion.__table__.drop(bind=bind, checkfirst=True)
    AutoTestProject.__table__.drop(bind=bind, checkfirst=True)
    op.execute("DROP INDEX IF EXISTS idx_rule_templates_active_purpose")
    op.execute("DROP INDEX IF EXISTS idx_test_case_skills_active_purpose")
    op.create_table(
        "auto_test_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("source", sa.String(50), nullable=False),
        sa.Column("source_path", sa.String(500)),
        sa.Column("status", sa.String(50), server_default="pending"),
        sa.Column("total", sa.Integer(), server_default="0"),
        sa.Column("passed", sa.Integer(), server_default="0"),
        sa.Column("failed", sa.Integer(), server_default="0"),
        sa.Column("skipped", sa.Integer(), server_default="0"),
        sa.Column("scripts_path", sa.String(500)),
        sa.Column("report_path", sa.String(500)),
        sa.Column("report_md_path", sa.String(500)),
        sa.Column("error_message", sa.Text()),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime()),
    )
    for table_name in ("test_case_rule_templates", "test_case_skills"):
        columns = {column["name"] for column in sa.inspect(bind).get_columns(table_name)}
        if "purpose" in columns:
            op.drop_column(table_name, "purpose")
