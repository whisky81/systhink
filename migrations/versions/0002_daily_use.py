import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def base(name: str, *columns: sa.schema.SchemaItem) -> None:
    op.create_table(
        name,
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(36), nullable=False, unique=True),
        *columns,
    )


def link(name: str, *, optional: bool = False) -> sa.Column[str]:
    return sa.Column(f"{name}_id", sa.String(36), sa.ForeignKey(f"{name}.id"), nullable=optional)


def text(name: str) -> sa.Column[str]:
    return sa.Column(name, sa.Text(), nullable=False, server_default="")


def upgrade() -> None:
    op.add_column("problem", text("purpose"))
    op.add_column("problem", sa.Column("closed_at", sa.String(32)))
    base(
        "event",
        link("problem"),
        sa.Column("occurred_at", sa.String(32), nullable=False),
        text("what"),
        text("just_before"),
    )
    base(
        "intervention",
        link("problem"),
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
    )
    base(
        "check_in",
        link("intervention"),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("done", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("intervention_id", "day", name="uq_check_in_day"),
    )
    base(
        "quick_fix_use",
        link("problem"),
        sa.Column("used_on", sa.Date(), nullable=False),
        sa.Column("amount", sa.Integer()),
    )
    base(
        "note",
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(32), nullable=False),
        sa.Column("updated_at", sa.String(32), nullable=False),
        sa.Column("lesson", sa.Integer()),
        link("problem", optional=True),
        link("intervention", optional=True),
        sa.CheckConstraint("length(body) > 0", name="ck_note_body_not_empty"),
    )


def downgrade() -> None:
    for name in ("note", "quick_fix_use", "check_in", "intervention", "event"):
        op.drop_table(name)
    with op.batch_alter_table("problem") as problem:
        problem.drop_column("closed_at")
        problem.drop_column("purpose")
