"""Store the confirmation of a generated functional test outline."""
from alembic import op
import sqlalchemy as sa

revision = "20261123_0023"
down_revision = "20261123_0022"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("test_case_outlines", sa.Column("outline_revision", sa.Integer()))
    op.add_column("test_case_outlines", sa.Column("outline_confirmed_at", sa.DateTime()))


def downgrade():
    op.drop_column("test_case_outlines", "outline_confirmed_at")
    op.drop_column("test_case_outlines", "outline_revision")
