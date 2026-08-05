"""Preserve LLM usage when deleting test case outlines.

Revision ID: 20260721_0007
Revises: 20260720_0006
"""
from alembic import op


revision = "20260721_0007"
down_revision = "20260720_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "llm_usages_outline_id_fkey",
        "llm_usages",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "llm_usages_outline_id_fkey",
        "llm_usages",
        "test_case_outlines",
        ["outline_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "llm_usages_outline_id_fkey",
        "llm_usages",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "llm_usages_outline_id_fkey",
        "llm_usages",
        "test_case_outlines",
        ["outline_id"],
        ["id"],
    )
