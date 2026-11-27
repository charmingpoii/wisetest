"""Store optional provider headers as encrypted credentials."""
from alembic import op
import sqlalchemy as sa

revision = "20261123_0022"
down_revision = "20261119_0021"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("model_connections", sa.Column("request_headers_encrypted", sa.Text()))


def downgrade():
    op.drop_column("model_connections", "request_headers_encrypted")
