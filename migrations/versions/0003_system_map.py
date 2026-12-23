import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def link(column: str, table: str) -> sa.Column[str]:
    return sa.Column(column, sa.String(36), sa.ForeignKey(f"{table}.id"), nullable=False)


def upgrade() -> None:
    op.create_table(
        "map_node",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(36), nullable=False, unique=True),
        link("problem_id", "problem"),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("stock", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "map_link",
        sa.Column("seq", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id", sa.String(36), nullable=False, unique=True),
        link("problem_id", "problem"),
        link("source_id", "map_node"),
        link("target_id", "map_node"),
        sa.Column("relation", sa.String(16), nullable=False),
        sa.Column("delayed", sa.Boolean(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("map_link")
    op.drop_table("map_node")
