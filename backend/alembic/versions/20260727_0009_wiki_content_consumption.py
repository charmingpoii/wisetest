"""Add document consumption, feedback, and wiki note data.

Revision ID: 20260727_0009
Revises: 20260722_0008
"""
from alembic import op
import sqlalchemy as sa


revision = "20260727_0009"
down_revision = "20260722_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("mime_type", sa.String(length=255), nullable=True))
    op.add_column("documents", sa.Column("page_count", sa.Integer(), nullable=True))
    op.add_column("documents", sa.Column("storage_backend", sa.String(length=30), nullable=False, server_default="local"))
    op.add_column("documents", sa.Column("storage_key", sa.String(length=1000), nullable=True))
    op.add_column("documents", sa.Column("parse_status", sa.String(length=30), nullable=False, server_default="pending"))
    op.add_column("documents", sa.Column("parse_error", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("index_status", sa.String(length=30), nullable=False, server_default="pending"))
    op.add_column("documents", sa.Column("index_error", sa.Text(), nullable=True))

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("chunk_key", sa.String(length=255), nullable=False),
        sa.Column("document_id", sa.Integer(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("source_start", sa.Integer(), nullable=True),
        sa.Column("source_end", sa.Integer(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("meta_info", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chunk_key"),
        sa.UniqueConstraint("document_id", "ordinal", name="uq_document_chunks_document_ordinal"),
    )
    op.create_index("ix_document_chunks_id", "document_chunks", ["id"])
    op.create_index("ix_document_chunks_chunk_key", "document_chunks", ["chunk_key"])
    op.create_index("ix_document_chunks_content_hash", "document_chunks", ["content_hash"])
    op.create_index("idx_document_chunks_document_page", "document_chunks", ["document_id", "page_number"])

    op.create_table(
        "content_evaluations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("target_type", sa.String(length=30), nullable=False),
        sa.Column("target_key", sa.String(length=255), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=True),
        sa.Column("vote", sa.Integer(), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("context_snapshot", sa.JSON(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("negative_status", sa.String(length=30), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("target_type", "target_key", "user_id", name="uq_content_evaluations_user_target"),
    )
    op.create_index("ix_content_evaluations_id", "content_evaluations", ["id"])
    op.create_index("idx_content_evaluations_target", "content_evaluations", ["target_type", "target_key", "is_active"])
    op.create_index("idx_content_evaluations_negative", "content_evaluations", ["vote", "negative_status", "is_active"])

    op.create_table(
        "wiki_notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("page_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("note_type", sa.String(length=30), nullable=False, server_default="page"),
        sa.Column("content", sa.Text(), nullable=False, server_default=""),
        sa.Column("visibility", sa.String(length=20), nullable=False, server_default="private"),
        sa.Column("color", sa.String(length=30), nullable=True),
        sa.Column("tags", sa.JSON(), nullable=True),
        sa.Column("anchor", sa.JSON(), nullable=True),
        sa.Column("page_content_hash", sa.String(length=64), nullable=True),
        sa.Column("anchor_status", sa.String(length=30), nullable=False, server_default="attached"),
        sa.Column("index_status", sa.String(length=30), nullable=False, server_default="not_indexed"),
        sa.Column("index_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["page_id"], ["wiki_pages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_wiki_notes_id", "wiki_notes", ["id"])
    op.create_index("idx_wiki_notes_page_visibility", "wiki_notes", ["page_id", "visibility"])
    op.create_index("idx_wiki_notes_user_page", "wiki_notes", ["user_id", "page_id"])
    op.create_index("idx_wiki_notes_index_status", "wiki_notes", ["index_status"])
    op.create_index(
        "uq_wiki_notes_page_note",
        "wiki_notes",
        ["page_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("note_type = 'page'"),
        sqlite_where=sa.text("note_type = 'page'"),
    )


def downgrade() -> None:
    op.drop_table("wiki_notes")
    op.drop_table("content_evaluations")
    op.drop_table("document_chunks")
    for column in (
        "index_error", "index_status", "parse_error", "parse_status",
        "storage_key", "storage_backend", "page_count", "mime_type",
    ):
        op.drop_column("documents", column)
