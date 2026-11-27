"""Private and shared model connections. No plaintext credentials."""
from alembic import op
import sqlalchemy as sa

revision = "20261117_0020"
down_revision = "20261019_0019"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("test_case_generation_runs", sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True))
    op.create_table(
        "model_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("base_url", sa.String(500), nullable=False),
        sa.Column("model", sa.String(150), nullable=False),
        sa.Column("api_key_encrypted", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("shared", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("checked_revision", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime()),
    )
    op.create_index("ix_model_connections_owner_id", "model_connections", ["owner_id"])


def downgrade():
    op.drop_column("test_case_generation_runs", "created_by")
    op.drop_table("model_connections")
