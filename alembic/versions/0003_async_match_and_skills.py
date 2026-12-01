"""analysis status for background jobs, extracted skills on applications

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("match_analyses") as batch_op:
        batch_op.add_column(
            sa.Column("status", sa.String(length=20), nullable=False, server_default="done")
        )
        batch_op.add_column(sa.Column("error", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("cv_text", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            )
        )
        batch_op.alter_column("score", existing_type=sa.Integer(), nullable=True)
        batch_op.alter_column("summary", existing_type=sa.Text(), nullable=True)
        batch_op.create_index("ix_match_analyses_status", ["status"])

    # Var olan analizler senkron akışta tamamlanmıştı; yeni kayıtlar pending başlar.
    with op.batch_alter_table("match_analyses") as batch_op:
        batch_op.alter_column(
            "status",
            existing_type=sa.String(length=20),
            existing_nullable=False,
            server_default="pending",
        )

    with op.batch_alter_table("applications") as batch_op:
        batch_op.add_column(sa.Column("skills", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("experience_years", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("seniority", sa.String(length=10), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("applications") as batch_op:
        batch_op.drop_column("seniority")
        batch_op.drop_column("experience_years")
        batch_op.drop_column("skills")

    op.execute("DELETE FROM match_analyses WHERE score IS NULL OR summary IS NULL")
    with op.batch_alter_table("match_analyses") as batch_op:
        batch_op.drop_index("ix_match_analyses_status")
        batch_op.alter_column("summary", existing_type=sa.Text(), nullable=False)
        batch_op.alter_column("score", existing_type=sa.Integer(), nullable=False)
        batch_op.drop_column("updated_at")
        batch_op.drop_column("cv_text")
        batch_op.drop_column("error")
        batch_op.drop_column("status")
