import json
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, fields
from datetime import UTC, date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ColumnElement,
    Connection,
    Date,
    Dialect,
    Engine,
    Executable,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    Select,
    String,
    Table,
    Text,
    UniqueConstraint,
    and_,
    bindparam,
    cast,
    create_engine,
    delete,
    event,
    false,
    func,
    insert,
    literal,
    make_url,
    select,
    union_all,
    update,
)
from sqlalchemy.exc import DBAPIError
from sqlalchemy.types import TypeDecorator

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import CheckIn, Intervention, Level, Outcome
from systhink.domain.member import (
    Guest,
    LoginCode,
    LoginSession,
    Member,
    OwnerMail,
    SignUp,
    SignUpRule,
    Standing,
    Usage,
)
from systhink.domain.note import Note, Pin
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem
from systhink.domain.quick_fix import QuickFixUse
from systhink.domain.snapshot import ID_PATTERN, Snapshot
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
SINGLE = "systhink_single"
THIS_MACHINE = {None, "", "127.0.0.1", "localhost", "::1"}
# Chặn một tài khoản làm đầy database của mọi người. Dùng bình thường nhiều năm vẫn chưa tới.
MAX_ROWS = 5_000
# Mỗi loại dữ liệu. Khoảng 5 triệu chữ, hơn mười lần một cuốn tiểu thuyết dài.
MAX_CHARACTERS = 5_000_000


def _table(name: str, *columns: Any, parents: tuple[str, ...] = ()) -> Table:
    """Mỗi dòng thuộc về một người.

    Khóa ngoại gồm cả user_id, nên chính database từ chối nối dòng của người này với người kia.
    Mã chỉ cần khác nhau trong dữ liệu của một người: hai người nhập cùng một file vẫn được.
    """
    return Table(
        name,
        metadata,
        # seq giữ đúng thứ tự tạo, kể cả khi hai dòng trùng thời điểm.
        Column("seq", Integer, primary_key=True, autoincrement=True),
        Column("user_id", String(36), nullable=False),
        Column("id", String(36), nullable=False),
        *columns,
        UniqueConstraint("user_id", "id", name=f"uq_{name}_id"),
        *(
            ForeignKeyConstraint(
                ["user_id", column],
                [f"{parent}.user_id", f"{parent}.id"],
                name=f"fk_{name}_{column}",
            )
            for column, parent in (link.split(">") for link in parents)
        ),
    )


def _id(name: str, *, optional: bool = False) -> Column[str]:
    return Column(name, String(36), nullable=optional)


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
        _id("problem_id"),
        Column("occurred_at", UtcDateTime, nullable=False),
        _text("what"),
        _text("just_before"),
        parents=("problem_id>problem",),
    ),
    Intervention: _table(
        "intervention",
        _id("problem_id"),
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
        parents=("problem_id>problem",),
    ),
    CheckIn: _table(
        "check_in",
        _id("intervention_id"),
        Column("day", Date, nullable=False),
        Column("done", Boolean, nullable=False),
        UniqueConstraint("user_id", "intervention_id", "day", name="uq_check_in_day"),
        parents=("intervention_id>intervention",),
    ),
    QuickFixUse: _table(
        "quick_fix_use",
        _id("problem_id"),
        Column("used_on", Date, nullable=False),
        Column("amount", BigInteger),
        parents=("problem_id>problem",),
    ),
    Note: _table(
        "note",
        Column("title", String(200), nullable=False, server_default=""),
        Column("body", Text, nullable=False),
        Column("created_at", UtcDateTime, nullable=False),
        Column("updated_at", UtcDateTime, nullable=False),
        Column("lesson", Integer),
        _id("problem_id", optional=True),
        _id("intervention_id", optional=True),
        CheckConstraint("length(body) > 0", name="ck_note_body_not_empty"),
        parents=(
            "problem_id>problem",
            "intervention_id>intervention",
        ),
    ),
    MapNode: _table(
        "map_node",
        _id("problem_id"),
        Column("name", String(60), nullable=False),
        Column("stock", Boolean, nullable=False),
        parents=("problem_id>problem",),
    ),
    MapLink: _table(
        "map_link",
        _id("problem_id"),
        _id("source_id"),
        _id("target_id"),
        Column("relation", EnumValue(Relation), nullable=False),
        Column("delayed", Boolean, nullable=False),
        parents=(
            "problem_id>problem",
            "source_id>map_node",
            "target_id>map_node",
        ),
    ),
    Pin: _table(
        "pin",
        _id("note_id"),
        _id("node_id"),
        UniqueConstraint("user_id", "note_id", "node_id", name="uq_pin_pair"),
        parents=("note_id>note", "node_id>map_node"),
    ),
    Member: _table(
        "member",
        Column("email", String(254), nullable=False),
        Column("added_at", UtcDateTime, nullable=False),
        Column("standing", EnumValue(Standing), nullable=False),
        Column("seen_at", UtcDateTime),
        UniqueConstraint("user_id", "email", name="uq_member_email"),
    ),
    LoginCode: _table(
        "login_code",
        Column("email", String(254), nullable=False),
        Column("source", String(64), nullable=False),
        Column("stranger", Boolean, nullable=False),
        Column("signature", String(64), nullable=False),
        Column("sent_at", UtcDateTime, nullable=False),
        Column("attempts", Integer, nullable=False),
        Column("used", Boolean, nullable=False, server_default=false()),
    ),
    LoginSession: _table(
        "login_session",
        _id("person_id"),
        Column("email", String(254), nullable=False),
        Column("signature", String(64), nullable=False),
        Column("device", String(60), nullable=False),
        Column("started_at", UtcDateTime, nullable=False),
        Column("seen_at", UtcDateTime),
    ),
    SignUpRule: _table(
        "sign_up_rule",
        Column("mode", EnumValue(SignUp), nullable=False),
    ),
    OwnerMail: _table(
        "owner_mail",
        _id("person_id"),
        Column("sent_at", UtcDateTime, nullable=False),
    ),
    Guest: _table(
        "guest",
        Column("source", String(64), nullable=False),
        Column("seen_at", UtcDateTime, nullable=False),
    ),
}


# Thứ người dùng viết ra, theo tên của nó trong Snapshot.
PARTS: Mapping[str, type[Any]] = {
    "problems": Problem,
    "events": Event,
    "interventions": Intervention,
    "check_ins": CheckIn,
    "quick_fix_uses": QuickFixUse,
    "notes": Note,
    "map_nodes": MapNode,
    "map_links": MapLink,
    "pins": Pin,
}


def make_engine(target: Path | str) -> Engine:
    """Path là file SQLite trên máy này. Chuỗi là địa chỉ Postgres."""
    if isinstance(target, Path):
        return _sqlite_engine(target)
    address = make_url(target.replace("postgres://", "postgresql://", 1))
    if address.host not in THIS_MACHINE and "sslmode" not in address.query:
        # Không ghi gì thì Postgres lặng lẽ chấp nhận cả đường truyền không mã hóa.
        address = address.update_query_dict({"sslmode": "require"})
    return create_engine(
        address.set(drivername="postgresql+psycopg"),
        # Database miễn phí tự ngủ sau năm phút và cắt mọi kết nối. Bỏ kết nối cũ trước lúc đó.
        pool_recycle=240,
        hide_parameters=True,
        # PgBouncer đổi kết nối giữa các transaction, nên câu lệnh chuẩn bị sẵn sẽ lạc mất.
        connect_args={"prepare_threshold": None},
    )


def _sqlite_engine(path: Path) -> Engine:
    # Lỗi SQL mặc định in cả giá trị ra log, tức là in cả ghi chú của người dùng.
    engine = create_engine(f"sqlite:///{path}", hide_parameters=True)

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
        # Lượt chỉ có một câu thì không cần giữ, và nhờ vậy câu đọc không phải đợi ai.
        single = connection.get_execution_options().get(SINGLE)
        connection.exec_driver_sql("BEGIN" if single else "BEGIN IMMEDIATE")

    return engine


type Cells = tuple[Any, ...]


class SqlReading(ABC):
    """Mọi câu lệnh ở đây và ở hai lớp con đều kèm user_id."""

    def __init__(self, user: Callable[[], str]) -> None:
        self._user = user

    @abstractmethod
    def _run(self, query: Executable) -> Sequence[Cells]: ...

    def get[T: Entity](self, kind: type[T], entity_id: str) -> T | None:
        # Mã đến từ địa chỉ trang. Postgres báo lỗi với ký tự NUL thay vì trả lời "không có".
        if not ID_PATTERN.fullmatch(entity_id):
            return None
        rows = self._run(select(*_columns(kind)).where(*self._mine(kind, entity_id)))
        return kind(*rows[0]) if rows else None

    def all[T: Entity](self, kind: type[T]) -> Sequence[T]:
        table = TABLES[kind]
        query = select(*_columns(kind)).where(table.c.user_id == self._user())
        return [kind(*row) for row in self._run(query.order_by(table.c.seq))]

    def _mine(self, kind: type[Any], entity_id: str) -> tuple[ColumnElement[bool], ...]:
        table = TABLES[kind]
        return table.c.user_id == self._user(), table.c.id == entity_id


class SqlTransaction(SqlReading):
    def __init__(self, connection: Connection, user_id: str) -> None:
        super().__init__(lambda: user_id)
        self._connection = connection
        self._user_id = user_id
        self._written: set[Table] = set()

    def _run(self, query: Executable) -> Sequence[Cells]:
        return _ask(query)(self._connection)

    def add(self, entity: Entity) -> None:
        table = TABLES[type(entity)]
        mine = select(func.count()).where(table.c.user_id == self._user_id)
        if self._connection.execute(mine).scalar_one() >= MAX_ROWS:
            raise RuleViolationError("Mỗi loại dữ liệu chỉ chứa được {n} mục.", n=MAX_ROWS)
        self._written.add(table)
        values = {"user_id": self._user_id, **asdict(entity)}
        self._connection.execute(insert(table).values(values))

    def replace(self, entity: Entity) -> None:
        table = TABLES[type(entity)]
        self._written.add(table)
        self._connection.execute(
            update(table).where(*self._mine(type(entity), entity.id)).values(asdict(entity))
        )

    def remove(self, entity: Entity) -> None:
        table = TABLES[type(entity)]
        self._connection.execute(delete(table).where(*self._mine(type(entity), entity.id)))

    def wipe(self) -> None:
        kinds = {table: kind for kind, table in TABLES.items()}
        # Bảng con trước, vì khóa ngoại không cho xóa bảng cha khi còn con.
        for table in reversed(metadata.sorted_tables):
            if kinds[table] in PARTS.values():
                self._connection.execute(delete(table).where(table.c.user_id == self._user_id))

    def check_room(self) -> None:
        """Gọi một lần ở cuối. Ai cũng đăng ký được, nên một người không được chiếm hết chỗ."""
        for table in self._written:
            query = select(_characters(table)).where(table.c.user_id == self._user_id)
            if self._connection.execute(query).scalar_one() > MAX_CHARACTERS:
                raise RuleViolationError("Bạn đã dùng hết chỗ lưu. Hãy tải dữ liệu về rồi xóa bớt.")


def _characters(table: Table) -> ColumnElement[int]:
    lengths = [func.length(column) for column in table.c if type(column.type) is Text]
    return func.coalesce(func.sum(sum(lengths, literal(0))), 0)


def _columns(kind: type[Any]) -> list[Column[Any]]:
    return [TABLES[kind].c[field.name] for field in fields(kind)]


def _ask_everything(dialect: str) -> Select[tuple[int, int, str]]:
    """Một câu hỏi lấy chín bảng. Mỗi dòng về dưới dạng một mảng JSON, vì các bảng khác cột nhau."""
    pack = func.json_build_array if dialect == "postgresql" else func.json_array
    parts = []
    for place, kind in enumerate(PARTS.values()):
        table = TABLES[kind]
        row = cast(pack(*_columns(kind)), Text).label("row")
        chosen = select(literal(place).label("place"), table.c.seq.label("seq"), row)
        parts.append(chosen.where(table.c.user_id == bindparam("user_id")))
    whole = union_all(*parts).subquery()
    return select(whole.c.place, whole.c.seq, whole.c.row).order_by(whole.c.place, whole.c.seq)


def _from_json(dialect: Dialect, column: Column[Any], value: Any) -> Any:
    kind = column.type
    if value is None:
        return None
    if isinstance(kind, Date):
        return date.fromisoformat(value)
    if isinstance(kind, Boolean):
        return bool(value)
    return kind.process_result_value(value, dialect) if isinstance(kind, TypeDecorator) else value


# Những gì trang đang dựng đã đọc, theo từng người. None nghĩa là không ở trong một trang nào.
_seen: ContextVar[dict[str, Snapshot] | None] = ContextVar("systhink_seen", default=None)


def _single(engine: Engine) -> Engine:
    """Cho những lượt chỉ có một câu. Câu đó tự nó đã nhất quán, nên Postgres không cần BEGIN và
    COMMIT: bớt được hai lượt đi về."""
    if engine.dialect.name == "postgresql":
        return engine.execution_options(isolation_level="AUTOCOMMIT")
    return engine.execution_options(**{SINGLE: True})


@contextmanager
def _begin[T](engine: Engine, first: Callable[[Connection], T]) -> Iterator[tuple[Connection, T]]:
    """Làm bước đầu tiên, rồi đưa ra kết nối để làm tiếp. Xong êm thì COMMIT.

    Kết nối để dành có thể đã bị cắt trong lúc máy chủ serverless ngủ. Hỏi thử trước mỗi lượt thì
    lần nào cũng mất thêm một lượt đi về, nên ở đây cứ làm luôn và chỉ làm lại khi gặp kết nối đứt.
    Vì thế bước đầu tiên phải là việc làm hai lần cũng như một: đọc, khóa, hoặc ghi một giá trị cố
    định.
    """
    try:
        connection, found = _try(engine, first)
    except DBAPIError as error:
        if not error.connection_invalidated:
            raise
        connection, found = _try(engine, first)
    with connection:
        yield connection, found
        connection.commit()


def _try[T](engine: Engine, first: Callable[[Connection], T]) -> tuple[Connection, T]:
    connection = engine.connect()
    try:
        connection.begin()
        return connection, first(connection)
    except BaseException:
        connection.close()
        raise


def _ask(query: Executable) -> Callable[[Connection], Sequence[Cells]]:
    return lambda connection: [tuple(row) for row in connection.execute(query)]


class SqlStore(SqlReading):
    def __init__(self, engine: Engine, user: Callable[[], str]) -> None:
        """user được hỏi lại ở mỗi lượt, vì một app phục vụ nhiều người."""
        super().__init__(user)
        self._engine = engine
        self._quick = _single(engine)
        self._everything = _ask_everything(engine.dialect.name)

    def _run(self, query: Executable) -> Sequence[Cells]:
        with _begin(self._quick, _ask(query)) as (_, rows):
            return rows

    @contextmanager
    def transaction(self) -> Iterator[SqlTransaction]:
        user_id = self._user()

        def lock(connection: Connection) -> None:
            # SQLite khóa cả file ở BEGIN IMMEDIATE. Với Postgres chỉ cần khóa theo từng người.
            if connection.dialect.name == "postgresql":
                key = func.hashtextextended(user_id, 0)
                connection.execute(select(func.pg_advisory_xact_lock(key)))

        try:
            with _begin(self._engine, lock) as (connection, _):
                mine = SqlTransaction(connection, user_id)
                yield mine
                mine.check_room()
        finally:
            # Vừa ghi, nên thứ đã đọc cho trang này thành cũ.
            (_seen.get() or {}).pop(user_id, None)

    def follow[A: Entity, B: Entity](
        self, kind: type[A], entity_id: str, field: str, other: type[B]
    ) -> tuple[A | None, B | None]:
        if not ID_PATTERN.fullmatch(entity_id):
            return None, None
        here, there = TABLES[kind], TABLES[other]
        whole = here.outerjoin(
            there, and_(there.c.user_id == here.c.user_id, there.c.id == here.c[field])
        )
        query = select(*_columns(kind), *_columns(other)).select_from(whole)
        rows = self._run(query.where(*self._mine(kind, entity_id)))
        if not rows:
            return None, None
        size = len(_columns(kind))
        its = rows[0][size:]
        return kind(*rows[0][:size]), None if its[0] is None else other(*its)

    def touch(self, kind: type[Entity], entity_id: str, seen_at: datetime) -> None:
        note = update(TABLES[kind]).where(*self._mine(kind, entity_id)).values(seen_at=seen_at)
        with _begin(self._quick, lambda connection: connection.execute(note)):
            pass

    def everything(self) -> Snapshot:
        user_id, seen = self._user(), _seen.get()
        if seen is None:
            return self._read_all(user_id)
        if user_id not in seen:
            seen[user_id] = self._read_all(user_id)
        return seen[user_id]

    def _read_all(self, user_id: str) -> Snapshot:
        kinds = [(name, kind, _columns(kind)) for name, kind in PARTS.items()]
        found: dict[str, list[Any]] = {name: [] for name in PARTS}
        for place, _seq, row in self._run(self._everything.params(user_id=user_id)):
            name, kind, columns = kinds[place]
            values = zip(columns, json.loads(row), strict=True)
            found[name].append(
                kind(*(_from_json(self._engine.dialect, column, value) for column, value in values))
            )
        return Snapshot(**{name: tuple(items) for name, items in found.items()})

    @contextmanager
    def page(self) -> Iterator[None]:
        token = _seen.set({})
        try:
            yield
        finally:
            _seen.reset(token)


class SqlCensus:
    """Nơi duy nhất nhìn qua ranh giới giữa mọi người, nên chỉ đếm và không đọc cột nào."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def usage(self) -> Mapping[str, Usage]:
        counts = [
            select(
                table.c.user_id, func.count().label("items"), _characters(table).label("size")
            ).group_by(table.c.user_id)
            for table in (TABLES[kind] for kind in PARTS.values())
        ]
        found: dict[str, Usage] = {}
        with _begin(_single(self._engine), _ask(union_all(*counts))) as (_, rows):
            for user_id, items, size in rows:
                old = found.get(user_id, Usage())
                found[user_id] = Usage(old.items + items, old.characters + size)
        return found
