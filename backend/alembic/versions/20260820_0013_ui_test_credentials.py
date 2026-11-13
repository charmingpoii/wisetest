"""Replace UI storage-state references with encrypted credentials.

Revision ID: 20260820_0013
Revises: 20260817_0012
"""
from alembic import op
import sqlalchemy as sa


revision = "20260820_0013"
down_revision = "20260817_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ui_test_scenarios", sa.Column("auth_credentials_encrypted", sa.Text(), nullable=True))
    op.drop_column("ui_test_scenarios", "auth_reference")


def downgrade() -> None:
    op.add_column("ui_test_scenarios", sa.Column("auth_reference", sa.String(length=255), nullable=True))
    op.drop_column("ui_test_scenarios", "auth_credentials_encrypted")
