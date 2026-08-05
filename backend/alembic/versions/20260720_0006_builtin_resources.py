"""Mark built-in rule templates and skills.

Revision ID: 20260720_0006
Revises: 20260717_0005
"""
from alembic import op
import sqlalchemy as sa


revision = "20260720_0006"
down_revision = "20260717_0005"
branch_labels = None
depends_on = None


def _add_builtin_column(table_name: str) -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns(table_name)}
    if "is_builtin" not in columns:
        op.add_column(
            table_name,
            sa.Column("is_builtin", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    op.execute(
        sa.text(
            f"UPDATE {table_name} SET is_builtin = true "
            "WHERE created_by IS NULL AND visibility = 'system'"
        )
    )


def upgrade() -> None:
    _add_builtin_column("test_case_rule_templates")
    _add_builtin_column("test_case_skills")


def downgrade() -> None:
    bind = op.get_bind()
    for table_name in ("test_case_rule_templates", "test_case_skills"):
        columns = {column["name"] for column in sa.inspect(bind).get_columns(table_name)}
        if "is_builtin" in columns:
            op.drop_column(table_name, "is_builtin")
