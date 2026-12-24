"""Ghi chú gắn được vào mục của hệ thống."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pin",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("note_id", sa.String(36), nullable=False),
        sa.Column("node_id", sa.String(36), nullable=False),
        sa.UniqueConstraint("user_id", "id", name="uq_pin_id"),
        sa.UniqueConstraint("user_id", "note_id", "node_id", name="uq_pin_pair"),
        sa.ForeignKeyConstraint(
            ["user_id", "note_id"], ["note.user_id", "note.id"], name="fk_pin_note_id"
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "node_id"], ["map_node.user_id", "map_node.id"], name="fk_pin_node_id"
        ),
    )


def downgrade() -> None:
    op.drop_table("pin")
