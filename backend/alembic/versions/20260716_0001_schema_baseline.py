"""Current application schema baseline.

Revision ID: 20260716_0001
Revises:
"""
from alembic import op

from app.db.base import Base
import app.db.models  # noqa: F401


revision = "20260716_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind(), checkfirst=True)
