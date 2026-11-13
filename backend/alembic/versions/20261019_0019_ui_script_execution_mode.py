"""Add immutable execution mode to Playwright script versions."""

from alembic import op
import sqlalchemy as sa


revision = "20261019_0019"
down_revision = "20260921_0018"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "ui_test_script_versions",
        sa.Column("execution_mode", sa.String(30), nullable=False, server_default="standard"),
    )


def downgrade():
    op.drop_column("ui_test_script_versions", "execution_mode")
