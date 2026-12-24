"""add users table and link ownership

Revision ID: 0002_users_and_owner
Revises: 0001_initial
Create Date: 2026-12-24 21:24:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_users_and_owner"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.add_column("links", sa.Column("user_id", sa.BigInteger(), nullable=True))
    op.create_index("ix_links_user_id", "links", ["user_id"], unique=False)
    op.create_foreign_key(
        "fk_links_user_id_users",
        "links",
        "users",
        ["user_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_links_user_id_users", "links", type_="foreignkey")
    op.drop_index("ix_links_user_id", table_name="links")
    op.drop_column("links", "user_id")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
