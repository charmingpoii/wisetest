"""Add job deduplication and worker heartbeats.

Revision ID: 20260716_0003
Revises: 20260716_0002
"""
from alembic import op
import sqlalchemy as sa

from app.db.models import WorkerHeartbeat


revision = "20260716_0003"
down_revision = "20260716_0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("background_jobs")}
    if "dedupe_key" not in columns:
        op.add_column("background_jobs", sa.Column("dedupe_key", sa.String(255), nullable=True))
    op.execute("CREATE INDEX IF NOT EXISTS idx_background_jobs_dedupe ON background_jobs (dedupe_key)")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_background_jobs_active_dedupe "
        "ON background_jobs (dedupe_key) "
        "WHERE dedupe_key IS NOT NULL AND status IN ('pending', 'running')"
    )
    WorkerHeartbeat.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    WorkerHeartbeat.__table__.drop(bind=op.get_bind(), checkfirst=True)
    op.execute("DROP INDEX IF EXISTS uq_background_jobs_active_dedupe")
    op.execute("DROP INDEX IF EXISTS idx_background_jobs_dedupe")
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("background_jobs")}
    if "dedupe_key" in columns:
        op.drop_column("background_jobs", "dedupe_key")
