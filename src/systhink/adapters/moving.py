"""Chuyển nhà: chép mọi dữ liệu sang một database mới còn trống, rồi đọc lại và so từng dòng.

Database cũ chỉ được đọc. Hỏng giữa chừng thì database mới trở lại trống như trước.
"""

from itertools import batched, zip_longest

from sqlalchemy import (
    Connection,
    Engine,
    String,
    Table,
    column,
    func,
    insert,
    inspect,
    select,
    table,
)
from sqlalchemy.exc import SQLAlchemyError

from systhink.adapters.database import metadata

BATCH = 500
# Bảng được trỏ tới đứng trước bảng trỏ tới nó.
TABLES = metadata.sorted_tables


class MovingError(Exception):
    """Lý do không chuyển được, viết cho chủ app đọc trong log."""


def move(old: Engine, new: Engine) -> int | None:
    """Số dòng đã chép. None là database mới đã có dữ liệu, nên không đụng vào."""
    try:
        return _move(old, new)
    except SQLAlchemyError as error:
        # Lời báo của Postgres có thể kèm chữ của người dùng, mà log build thì nằm lại.
        name = type(error).__name__
    raise MovingError(f"Không chép được ({name}). Chưa có gì thay đổi.")


def _move(old: Engine, new: Engine) -> int | None:
    with old.connect() as source, new.begin() as target:
        if new.dialect.name == "postgresql":
            # Mọi bảng được đọc ở cùng một thời điểm, kể cả khi có người đang viết.
            source.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
            # Hai lần deploy cùng lúc thì lần sau đợi lần trước, rồi thấy là đã chép xong.
            target.execute(select(func.pg_advisory_xact_lock(2)))
        if any(target.execute(select(one.c.seq).limit(1)).first() for one in TABLES):
            return None
        before, after = _version(source), _version(target)
        if before != after:
            raise MovingError(
                f"Hai database khác phiên bản bảng ({before or 'chưa có bảng'} và {after}). "
                "Hãy deploy bản này khi chưa nối database mới, rồi nối và deploy lại."
            )
        return sum(_copy(one, source, target) for one in TABLES)


def _version(connection: Connection) -> str:
    """Migration cuối cùng đã chạy. Rỗng là chưa chạy lần nào."""
    if not inspect(connection).has_table("alembic_version"):
        return ""
    version = column("version_num", String)
    return str(connection.scalar(select(version).select_from(table("alembic_version"))))


def _copy(one: Table, source: Connection, target: Connection) -> int:
    rows = select(one).order_by(one.c.seq).execution_options(yield_per=BATCH)
    for some in batched(source.execute(rows).mappings(), BATCH, strict=False):
        target.execute(insert(one), [dict(row) for row in some])
    if target.dialect.name == "postgresql":
        # Không báo cho Postgres số lớn nhất vừa chép thì dòng mới đầu tiên sẽ xin một số đã dùng.
        last = func.pg_get_serial_sequence(one.name, "seq")
        used = select(func.coalesce(func.max(one.c.seq), 1), func.count() > 0).subquery()
        target.execute(select(func.setval(last, *used.c)))
    count = 0
    with source.execute(rows) as before, target.execute(rows) as after:
        for old, new in zip_longest(before, after):
            if old != new:
                raise MovingError(f"Bảng {one.name} chép sang không khớp. Chưa có gì thay đổi.")
            count += 1
    return count
