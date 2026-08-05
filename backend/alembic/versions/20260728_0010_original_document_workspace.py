"""Add original-document notes and preview artifacts.

Revision ID: 20260728_0010
Revises: 20260727_0009
"""
from alembic import op
import sqlalchemy as sa


revision = "20260728_0010"
down_revision = "20260727_0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("preview_status", sa.String(length=30), nullable=False, server_default="not_required"))
    op.add_column("documents", sa.Column("preview_error", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("preview_storage_backend", sa.String(length=30), nullable=True))
    op.add_column("documents", sa.Column("preview_storage_key", sa.String(length=1000), nullable=True))
    op.add_column("documents", sa.Column("preview_mime_type", sa.String(length=255), nullable=True))
    op.add_column("documents", sa.Column("preview_source_hash", sa.String(length=64), nullable=True))

    op.add_column("wiki_notes", sa.Column("document_id", sa.Integer(), nullable=True))
    op.add_column("wiki_notes", sa.Column("document_content_hash", sa.String(length=64), nullable=True))
    op.alter_column("wiki_notes", "page_id", existing_type=sa.Integer(), nullable=True)
    op.create_foreign_key(
        "fk_wiki_notes_document_id_documents",
        "wiki_notes",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        "ck_wiki_notes_single_target",
        "wiki_notes",
        "(page_id IS NOT NULL AND document_id IS NULL) OR "
        "(page_id IS NULL AND document_id IS NOT NULL)",
    )
    op.create_index("idx_wiki_notes_document_visibility", "wiki_notes", ["document_id", "visibility"])
    op.create_index("idx_wiki_notes_user_document", "wiki_notes", ["user_id", "document_id"])
    op.create_index(
        "uq_wiki_notes_document_note",
        "wiki_notes",
        ["document_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("note_type = 'page' AND document_id IS NOT NULL"),
        sqlite_where=sa.text("note_type = 'page' AND document_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM wiki_notes WHERE document_id IS NOT NULL")
    op.drop_index("uq_wiki_notes_document_note", table_name="wiki_notes")
    op.drop_index("idx_wiki_notes_user_document", table_name="wiki_notes")
    op.drop_index("idx_wiki_notes_document_visibility", table_name="wiki_notes")
    op.drop_constraint("ck_wiki_notes_single_target", "wiki_notes", type_="check")
    op.drop_constraint("fk_wiki_notes_document_id_documents", "wiki_notes", type_="foreignkey")
    op.drop_column("wiki_notes", "document_content_hash")
    op.drop_column("wiki_notes", "document_id")
    op.alter_column("wiki_notes", "page_id", existing_type=sa.Integer(), nullable=False)

    for column in (
        "preview_source_hash",
        "preview_mime_type",
        "preview_storage_key",
        "preview_storage_backend",
        "preview_error",
        "preview_status",
    ):
        op.drop_column("documents", column)
