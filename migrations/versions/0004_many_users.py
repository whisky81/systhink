"""Mỗi dòng thuộc về một người. Dữ liệu có từ trước thuộc về chủ app.

SQLite không sửa được khóa ngoại của bảng đã có, nên đọc hết ra, dựng lại bảng, rồi ghi vào. Cả
quá trình nằm trong một transaction: hỏng giữa chừng thì dữ liệu cũ còn nguyên.
"""

from collections.abc import Callable
from typing import Any

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

OWNER = "owner"
# Cha đứng trước con.
ORDER = (
    "problem",
    "event",
    "intervention",
    "check_in",
    "quick_fix_use",
    "note",
    "map_node",
    "map_link",
)


def key(name: str, *, optional: bool = False) -> sa.Column[str]:
    return sa.Column(name, sa.String(36), nullable=optional)


def text(name: str) -> sa.Column[str]:
    return sa.Column(name, sa.Text(), nullable=False, server_default="")


def moment(name: str, *, optional: bool = False) -> sa.Column[str]:
    return sa.Column(name, sa.String(32), nullable=optional)


def columns_of(shared: bool) -> dict[str, list[sa.schema.SchemaItem]]:
    """shared: bản cũ, một người dùng, không có user_id."""
    per_user = [] if shared else ["user_id"]
    return {
        "problem": [
            sa.Column("title", sa.String(200), nullable=False),
            moment("created_at"),
            text("purpose"),
            moment("closed_at", optional=True),
            sa.CheckConstraint("length(title) > 0", name="ck_problem_title_not_empty"),
        ],
        "event": [key("problem_id"), moment("occurred_at"), text("what"), text("just_before")],
        "intervention": [
            key("problem_id"),
            sa.Column("level", sa.String(16), nullable=False),
            sa.Column("started_on", sa.Date(), nullable=False),
            sa.Column("review_on", sa.Date(), nullable=False),
            sa.Column("outcome", sa.String(16)),
            text("action"),
            sa.Column("one_time", sa.Boolean(), nullable=False),
            text("when"),
            text("easier"),
            text("slack"),
            text("learned"),
            sa.CheckConstraint("review_on > started_on", name="ck_intervention_review_after_start"),
        ],
        "check_in": [
            key("intervention_id"),
            sa.Column("day", sa.Date(), nullable=False),
            sa.Column("done", sa.Boolean(), nullable=False),
            sa.UniqueConstraint(*per_user, "intervention_id", "day", name="uq_check_in_day"),
        ],
        "quick_fix_use": [
            key("problem_id"),
            sa.Column("used_on", sa.Date(), nullable=False),
            sa.Column("amount", sa.BigInteger()),
        ],
        "note": [
            sa.Column("body", sa.Text(), nullable=False),
            moment("created_at"),
            moment("updated_at"),
            sa.Column("lesson", sa.Integer()),
            key("problem_id", optional=True),
            key("intervention_id", optional=True),
            sa.CheckConstraint("length(body) > 0", name="ck_note_body_not_empty"),
        ],
        "map_node": [
            key("problem_id"),
            sa.Column("name", sa.String(60), nullable=False),
            sa.Column("stock", sa.Boolean(), nullable=False),
        ],
        "map_link": [
            key("problem_id"),
            key("source_id"),
            key("target_id"),
            sa.Column("relation", sa.String(16), nullable=False),
            sa.Column("delayed", sa.Boolean(), nullable=False),
        ],
    }


PARENTS = {
    "problem_id": "problem",
    "intervention_id": "intervention",
    "source_id": "map_node",
    "target_id": "map_node",
}


def seq() -> sa.Column[int]:
    return sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True)


def create_per_user(name: str, columns: list[Any]) -> sa.Table:
    links = [c.name for c in columns if isinstance(c, sa.Column) and c.name in PARENTS]
    return op.create_table(
        name,
        seq(),
        key("user_id"),
        key("id"),
        *columns,
        sa.UniqueConstraint("user_id", "id", name=f"uq_{name}_id"),
        *(
            sa.ForeignKeyConstraint(
                ["user_id", link],
                [f"{PARENTS[link]}.user_id", f"{PARENTS[link]}.id"],
                name=f"fk_{name}_{link}",
            )
            for link in links
        ),
    )


def create_shared(name: str, columns: list[Any]) -> sa.Table:
    links = [c.name for c in columns if isinstance(c, sa.Column) and c.name in PARENTS]
    return op.create_table(
        name,
        seq(),
        sa.Column("id", sa.String(36), nullable=False, unique=True),
        *columns,
        *(sa.ForeignKeyConstraint([link], [f"{PARENTS[link]}.id"]) for link in links),
    )


def rebuild(
    create: Callable[[str, list[Any]], sa.Table],
    columns: dict[str, list[sa.schema.SchemaItem]],
    convert: Callable[[dict[str, Any]], dict[str, Any]],
) -> None:
    connection = op.get_bind()
    old = sa.MetaData()
    old.reflect(connection, only=ORDER)
    rows = {
        name: [
            convert(dict(row)) for row in connection.execute(sa.select(old.tables[name])).mappings()
        ]
        for name in ORDER
    }
    for name in reversed(ORDER):
        op.drop_table(name)
    for name in ORDER:
        table = create(name, columns[name])
        if rows[name]:
            op.bulk_insert(table, rows[name])


def upgrade() -> None:
    rebuild(create_per_user, columns_of(shared=False), lambda row: {"user_id": OWNER, **row})
    create_per_user(
        "member",
        [
            sa.Column("email", sa.String(254), nullable=False),
            moment("added_at"),
            moment("removed_at", optional=True),
            sa.UniqueConstraint("user_id", "email", name="uq_member_email"),
        ],
    )
    create_per_user(
        "login_code",
        [
            sa.Column("email", sa.String(254), nullable=False),
            sa.Column("signature", sa.String(64), nullable=False),
            moment("sent_at"),
            sa.Column("attempts", sa.Integer(), nullable=False),
        ],
    )


def downgrade() -> None:
    others = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM problem WHERE user_id != :owner"), {"owner": OWNER}
    )
    if others:
        # Bản cũ chỉ có một người dùng. Lùi lại sẽ trộn dữ liệu của mọi người vào nhau.
        raise RuntimeError("Đang có dữ liệu của nhiều người nên không lùi lại được.")
    op.drop_table("login_code")
    op.drop_table("member")
    rebuild(
        create_shared,
        columns_of(shared=True),
        lambda row: {name: value for name, value in row.items() if name != "user_id"},
    )
