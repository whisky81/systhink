"""Phân biệt mã đã dùng với mã bị gõ sai, để đếm được số lần gõ sai."""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "login_code", sa.Column("used", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    op.drop_column("login_code", "used")
