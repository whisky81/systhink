"""Bản thay thế có kết quả cố định cho đồng hồ, ID và database."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import Engine

from systhink.adapters.database import SqlStore, make_engine
from systhink.services.journal import Journal
from systhink.web.app import create_app

ROOT = Path(__file__).parent.parent
# Dấu vân tay của mọi request mà fuzz đã gửi, in ra ở cuối lần chạy (xem conftest.py).
REQUESTS = sha256()
REQUESTS_EMPTY = REQUESTS.hexdigest()

START = datetime(2026, 1, 1, 5, tzinfo=UTC)


@dataclass
class FakeClock:
    current: datetime = START

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current

    def skip(self, days: int) -> None:
        self.current += timedelta(days=days)


@dataclass
class SequentialIds:
    issued: list[str] = field(default_factory=list)

    def new_id(self) -> str:
        self.issued.append(f"id-{len(self.issued) + 1}")
        return self.issued[-1]


ENGINES: list[Engine] = []


def tracked_engine(db: Path) -> Engine:
    """Mọi engine được đóng sau mỗi test (xem conftest.py), để không còn kết nối treo."""
    ENGINES.append(make_engine(db))
    return ENGINES[-1]


def alembic_config(db: Path) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["db_path"] = db
    return config


def build_journal(db: Path, clock: FakeClock | None = None) -> Journal:
    command.upgrade(alembic_config(db), "head")
    store = SqlStore(tracked_engine(db))
    return Journal(store, clock or FakeClock(), SequentialIds(), ZoneInfo("Asia/Ho_Chi_Minh"))


def build_test_app(db: Path, clock: FakeClock | None = None) -> FastAPI:
    return create_app(build_journal(db, clock), ["testserver", "localhost"])
