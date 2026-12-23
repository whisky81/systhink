from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, fields
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Connection,
    Date,
    Dialect,
    Engine,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
    event,
    insert,
    select,
    update,
)
from sqlalchemy.types import TypeDecorator

from systhink.domain.intervention import CheckIn, Intervention, Level, Outcome
from systhink.domain.note import Note
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixUse
from systhink.domain.system_map import MapLink, MapNode, Relation
from systhink.ports import Entity


class UtcDateTime(TypeDecorator[datetime]):
    """SQLite không có kiểu thời gian. Lưu dạng chữ, luôn theo UTC."""

    impl = String(32)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, _dialect: Dialect) -> str | None:
        return None if value is None else value.astimezone(UTC).isoformat()

    def process_result_value(self, value: str | None, _dialect: Dialect) -> datetime | None:
        return None if value is None else datetime.fromisoformat(value)


class EnumValue(TypeDecorator[Enum]):
    """Lưu giá trị của enum, không lưu tên, để đổi tên trong code không làm hỏng dữ liệu cũ."""

    impl = String(16)
    cache_ok = True

    def __init__(self, kind: type[Enum]) -> None:
        super().__init__()
        self.kind = kind

    def process_bind_param(self, value: Enum | None, _dialect: Dialect) -> str | None:
        return None if value is None else str(value.value)

    def process_result_value(self, value: str | None, _dialect: Dialect) -> Enum | None:
        return None if value is None else self.kind(int(value) if self.kind is Level else value)


metadata = MetaData()


def _table(name: str, *columns: Any) -> Table:
    # seq giữ đúng thứ tự tạo, kể cả khi hai dòng trùng thời điểm.
    seq = Column("seq", Integer, primary_key=True, autoincrement=True)
    return Table(
        name, metadata, seq, Column("id", String(36), nullable=False, unique=True), *columns
    )


def _belongs_to(name: str, *, optional: bool = False) -> Column[str]:
    return Column(f"{name}_id", String(36), ForeignKey(f"{name}.id"), nullable=optional)


def _text(name: str) -> Column[str]:
    return Column(name, Text, nullable=False, server_default="")


TABLES: Mapping[type[Any], Table] = {
    Problem: _table(
        "problem",
        Column("title", String(200), nullable=False),
        Column("created_at", UtcDateTime, nullable=False),
        _text("purpose"),
        Column("closed_at", UtcDateTime),
        CheckConstraint("length(title) > 0", name="ck_problem_title_not_empty"),
    ),
    Event: _table(
        "event",
        _belongs_to("problem"),
        Column("occurred_at", UtcDateTime, nullable=False),
        _text("what"),
        _text("just_before"),
    ),
    Intervention: _table(
        "intervention",
        _belongs_to("problem"),
        Column("level", EnumValue(Level), nullable=False),
        Column("started_on", Date, nullable=False),
        Column("review_on", Date, nullable=False),
        Column("outcome", EnumValue(Outcome)),
        _text("action"),
        Column("one_time", Boolean, nullable=False),
        _text("when"),
        _text("easier"),
        _text("slack"),
        _text("learned"),
        CheckConstraint("review_on > started_on", name="ck_intervention_review_after_start"),
    ),
    CheckIn: _table(
        "check_in",
        _belongs_to("intervention"),
        Column("day", Date, nullable=False),
        Column("done", Boolean, nullable=False),
        UniqueConstraint("intervention_id", "day", name="uq_check_in_day"),
    ),
    QuickFixUse: _table(
        "quick_fix_use",
        _belongs_to("problem"),
        Column("used_on", Date, nullable=False),
        Column("amount", Integer),
    ),
    Note: _table(
        "note",
        Column("body", Text, nullable=False),
        Column("created_at", UtcDateTime, nullable=False),
        Column("updated_at", UtcDateTime, nullable=False),
        Column("lesson", Integer),
        _belongs_to("problem", optional=True),
        _belongs_to("intervention", optional=True),
        CheckConstraint("length(body) > 0", name="ck_note_body_not_empty"),
    ),
    MapNode: _table(
        "map_node",
        _belongs_to("problem"),
        Column("name", String(60), nullable=False),
        Column("stock", Boolean, nullable=False),
    ),
    MapLink: _table(
        "map_link",
        _belongs_to("problem"),
        Column("source_id", String(36), ForeignKey("map_node.id"), nullable=False),
        Column("target_id", String(36), ForeignKey("map_node.id"), nullable=False),
        Column("relation", EnumValue(Relation), nullable=False),
        Column("delayed", Boolean, nullable=False),
    ),
}


def make_engine(path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def configure(connection: Any, _record: Any) -> None:
        # Tắt cơ chế tự mở transaction của sqlite3 để tự mở bằng BEGIN IMMEDIATE bên dưới.
        connection.isolation_level = None
        # SQLite tắt khóa ngoại theo mặc định và phải bật lại cho từng kết nối.
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute("PRAGMA journal_mode=WAL")

    @event.listens_for(engine, "begin")
    def begin(connection: Connection) -> None:
        # Giữ quyền ghi ngay từ đầu. Nếu không, hai yêu cầu cùng lúc có thể cùng đọc thấy
        # "mới có 2 thay đổi đang chạy" rồi cùng thêm cái thứ ba.
        connection.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


class SqlTransaction:
    def __init__(self, connection: Connection) -> None:
        self._connection = connection

    def add(self, entity: Entity) -> None:
        self._connection.execute(insert(TABLES[type(entity)]).values(asdict(entity)))

    def replace(self, entity: Entity) -> None:
        table = TABLES[type(entity)]
        self._connection.execute(
            update(table).where(table.c.id == entity.id).values(asdict(entity))
        )

    def remove(self, entity: Entity) -> None:
        table = TABLES[type(entity)]
        self._connection.execute(delete(table).where(table.c.id == entity.id))

    def get[T: Entity](self, kind: type[T], entity_id: str) -> T | None:
        table = TABLES[kind]
        query = select(*_columns(kind)).where(table.c.id == entity_id)
        row = self._connection.execute(query).mappings().one_or_none()
        return None if row is None else kind(**row)

    def all[T: Entity](self, kind: type[T]) -> Sequence[T]:
        query = select(*_columns(kind)).order_by(TABLES[kind].c.seq)
        return [kind(**row) for row in self._connection.execute(query).mappings()]


def _columns(kind: type[Any]) -> list[Column[Any]]:
    return [TABLES[kind].c[field.name] for field in fields(kind)]


class SqlStore:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @contextmanager
    def transaction(self) -> Iterator[SqlTransaction]:
        with self._engine.begin() as connection:
            yield SqlTransaction(connection)
