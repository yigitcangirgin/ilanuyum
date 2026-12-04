"""cv and chunk tables with embeddings, indexed flag on applications

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.types import EmbeddingType

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    with op.batch_alter_table("applications") as batch_op:
        batch_op.add_column(
            sa.Column("indexed", sa.Boolean(), nullable=False, server_default=sa.false())
        )

    op.create_table(
        "cvs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("indexed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "chunks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "owner_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cv_id", sa.Integer(), sa.ForeignKey("cvs.id", ondelete="CASCADE")),
        sa.Column(
            "application_id",
            sa.Integer(),
            sa.ForeignKey("applications.id", ondelete="CASCADE"),
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", EmbeddingType(), nullable=False),
        sa.CheckConstraint(
            "(cv_id IS NOT NULL AND application_id IS NULL) "
            "OR (cv_id IS NULL AND application_id IS NOT NULL)",
            name="ck_chunks_one_owner_document",
        ),
    )
    op.create_index("ix_chunks_owner_id", "chunks", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_chunks_owner_id", table_name="chunks")
    op.drop_table("chunks")
    op.drop_table("cvs")
    with op.batch_alter_table("applications") as batch_op:
        batch_op.drop_column("indexed")
