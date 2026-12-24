"""Người mới tự đăng ký, và phiên đăng nhập nằm trong database."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def per_user(name: str, *columns: sa.Column[object]) -> None:
    op.create_table(
        name,
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("id", sa.String(36), nullable=False),
        *columns,
        sa.UniqueConstraint("user_id", "id", name=f"uq_{name}_id"),
    )


def upgrade() -> None:
    op.add_column(
        "member", sa.Column("standing", sa.String(16), nullable=False, server_default="active")
    )
    op.execute("UPDATE member SET standing = 'blocked' WHERE removed_at IS NOT NULL")
    op.drop_column("member", "removed_at")
    op.add_column("member", sa.Column("seen_at", sa.String(32)))
    # Mã chỉ sống 10 phút, nên bỏ đi rồi xin lại là được.
    op.drop_table("login_code")
    per_user(
        "login_code",
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("stranger", sa.Boolean(), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
        sa.Column("sent_at", sa.String(32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    per_user(
        "login_session",
        sa.Column("person_id", sa.String(36), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
        sa.Column("device", sa.String(60), nullable=False),
        sa.Column("started_at", sa.String(32), nullable=False),
    )
    per_user("sign_up_rule", sa.Column("mode", sa.String(16), nullable=False))


def downgrade() -> None:
    op.drop_table("sign_up_rule")
    op.drop_table("login_session")
    op.drop_table("login_code")
    per_user(
        "login_code",
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
        sa.Column("sent_at", sa.String(32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
    )
    op.add_column("member", sa.Column("removed_at", sa.String(32)))
    # Bản cũ không có trạng thái chờ duyệt. Khóa lại thì an toàn hơn là cho vào.
    op.execute("UPDATE member SET removed_at = added_at WHERE standing != 'active'")
    op.drop_column("member", "seen_at")
    op.drop_column("member", "standing")
