"""Add Responses protocol selection to model connections."""
from alembic import op
import sqlalchemy as sa

revision = "20261119_0021"
down_revision = "20261117_0020"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("model_connections", sa.Column("protocol", sa.String(24), nullable=False, server_default="chat_completions"))


def downgrade():
    op.drop_column("model_connections", "protocol")
