"""Add verified automation experience memory."""
from alembic import op
import sqlalchemy as sa


revision = "20260917_0017"
down_revision = "20260917_0016"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "automation_memories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("automation_type", sa.String(20), nullable=False),
        sa.Column("scope", sa.String(20), nullable=False),
        sa.Column("resource_type", sa.String(30), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=False),
        sa.Column("source_version_id", sa.Integer(), nullable=False),
        sa.Column("source_execution_id", sa.Integer(), nullable=False),
        sa.Column("problem", sa.Text(), nullable=False),
        sa.Column("strategy", sa.Text(), nullable=False),
        sa.Column("verification", sa.JSON(), nullable=False),
        sa.Column("vector_status", sa.String(30), nullable=False),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("published_by", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("published_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("resource_type", "source_execution_id", name="uq_automation_memory_execution"),
    )
    op.create_index("ix_automation_memories_id", "automation_memories", ["id"])
    op.create_index("ix_automation_memories_automation_type", "automation_memories", ["automation_type"])
    op.create_index("ix_automation_memories_scope", "automation_memories", ["scope"])
    op.create_index("ix_automation_memories_resource_id", "automation_memories", ["resource_id"])
    op.create_index("idx_automation_memory_resource", "automation_memories", ["resource_type", "resource_id", "scope"])


def downgrade():
    op.drop_table("automation_memories")
