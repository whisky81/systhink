"""Ai đang mở app, và đếm số lần nhắn chủ app."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("login_session", sa.Column("seen_at", sa.String(32)))
    op.create_table(
        "owner_mail",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("person_id", sa.String(36), nullable=False),
        sa.Column("sent_at", sa.String(32), nullable=False),
        sa.UniqueConstraint("user_id", "id", name="uq_owner_mail_id"),
    )


def downgrade() -> None:
    op.drop_table("owner_mail")
    op.drop_column("login_session", "seen_at")
