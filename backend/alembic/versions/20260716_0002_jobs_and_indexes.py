"""Add durable jobs and query indexes.

Revision ID: 20260716_0002
Revises: 20260716_0001
"""
from alembic import op

from app.db.models import BackgroundJob


revision = "20260716_0002"
down_revision = "20260716_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    BackgroundJob.__table__.create(bind=bind, checkfirst=True)
    op.execute("CREATE INDEX IF NOT EXISTS idx_documents_status_created ON documents (status, created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_outlines_status_created ON test_case_outlines (status, created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS idx_test_cases_approval_created ON test_cases (approval_status, created_at)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_test_cases_approval_created")
    op.execute("DROP INDEX IF EXISTS idx_outlines_status_created")
    op.execute("DROP INDEX IF EXISTS idx_documents_status_created")
    BackgroundJob.__table__.drop(bind=op.get_bind(), checkfirst=True)
