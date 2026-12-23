"""Sao lưu và khôi phục file SQLite, kể cả khi app đang chạy.

Không chép file bằng cp: phần mới ghi nằm trong file -wal bên cạnh, nên bản chép có thể thiếu
hoặc hỏng. API backup của SQLite chụp đúng một thời điểm.
"""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from systhink.domain.retention import worth_keeping

NAME = "systhink-%Y%m%dT%H%M%SZ.db"


class BackupError(Exception):
    pass


@contextmanager
def _open(path: Path, mode: str) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True)) as database:
        database.execute("PRAGMA busy_timeout=10000")
        yield database


def check(path: Path) -> None:
    """Bản backup chưa kiểm tra thì chưa phải là backup."""
    try:
        with _open(path, "ro") as database:
            problems = [row[0] for row in database.execute("PRAGMA integrity_check")]
            broken_links = database.execute("PRAGMA foreign_key_check").fetchall()
            version = database.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.Error as error:
        raise BackupError(
            f"{path.name} không phải là dữ liệu systhink đọc được: {error}"
        ) from error
    if problems != ["ok"] or broken_links or version is None:
        raise BackupError(f"{path.name} bị hỏng, đừng dùng bản này.")


def taken_at(path: Path) -> datetime | None:
    try:
        return datetime.strptime(path.name, NAME).replace(tzinfo=UTC)
    except ValueError:
        return None


def list_backups(folder: Path) -> dict[datetime, Path]:
    found = {taken_at(path): path for path in folder.iterdir()}
    return {moment: found[moment] for moment in sorted(m for m in found if m is not None)}


def _copy(source: Path, target: Path, mode: str) -> None:
    with _open(source, "ro") as old, _open(target, mode) as new:
        old.backup(new)


def back_up(database: Path, folder: Path, now: datetime) -> Path:
    if not database.exists():
        raise BackupError(f"Không thấy dữ liệu ở {database}.")
    target = folder / now.astimezone(UTC).strftime(NAME)
    # Ghi ra tên tạm trước. Mất điện giữa chừng thì không để lại một bản trông như thật.
    draft = target.with_suffix(".tmp")
    draft.unlink(missing_ok=True)
    _copy(database, draft, "rwc")
    with _open(draft, "rw") as copy:
        # Bản backup là một file duy nhất, không kèm -wal.
        copy.execute("PRAGMA journal_mode=DELETE")
    check(draft)
    with draft.open("rb") as written:
        os.fsync(written.fileno())
    draft.replace(target)
    backups = list_backups(folder)
    for moment in backups.keys() - worth_keeping(backups.keys()):
        backups[moment].unlink()
    return target


def has_content(database: Path) -> bool:
    if not database.exists():
        return False
    with _open(database, "ro") as current:
        tables = current.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "AND name != 'alembic_version'"
        ).fetchall()
        # Tên bảng lấy từ chính database, không phải từ người dùng.
        return any(
            current.execute(f'SELECT 1 FROM "{name}" LIMIT 1').fetchone()  # noqa: S608
            for (name,) in tables
        )


def restore(backup: Path, database: Path, folder: Path, now: datetime, *, replace: bool) -> None:
    check(backup)
    if has_content(database):
        if not replace:
            raise BackupError("App đang có dữ liệu. Thêm --replace nếu muốn thay bằng bản này.")
        kept = folder / f"before-restore-{now:%Y%m%dT%H%M%SZ}.db"
        _copy(database, kept, "rwc")
        check(kept)
    database.parent.mkdir(parents=True, exist_ok=True)
    # SQLite chép trong một transaction: hoặc xong hết, hoặc dữ liệu cũ còn nguyên.
    _copy(backup, database, "rwc")
    check(database)
