"""Bản thay thế có kết quả cố định cho đồng hồ, ID và database."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI

from systhink.adapters.database import SqlProblemRepository, make_engine
from systhink.services.problems import ProblemService
from systhink.web.app import create_app

ROOT = Path(__file__).parent.parent
# Dấu vân tay của mọi request mà fuzz đã gửi, in ra ở cuối lần chạy (xem conftest.py).
REQUESTS = sha256()
REQUESTS_EMPTY = REQUESTS.hexdigest()

START = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class FakeClock:
    current: datetime = START

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


@dataclass
class SequentialIds:
    issued: list[str] = field(default_factory=list)

    def new_id(self) -> str:
        self.issued.append(f"id-{len(self.issued) + 1}")
        return self.issued[-1]


def alembic_config(db: Path) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["db_path"] = db
    return config


def build_test_app(db: Path) -> FastAPI:
    command.upgrade(alembic_config(db), "head")
    repository = SqlProblemRepository(make_engine(db))
    return create_app(
        ProblemService(repository, FakeClock(), SequentialIds()), ["testserver", "localhost"]
    )
