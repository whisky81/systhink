"""Bản thay thế có kết quả cố định cho đồng hồ, ID và database."""

import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import Engine, create_engine, text

from systhink.adapters.database import SqlCensus, SqlStore, make_engine
from systhink.ports import MailError
from systhink.services.access import ACCOUNTS, GUESTS, MIN_SECRET, OWNER, Access
from systhink.services.journal import Journal
from systhink.web.app import create_app
from systhink.web.hours import zone_or
from systhink.web.login import current_user

ROOT = Path(__file__).parent.parent
# Dấu vân tay của mọi request mà fuzz đã gửi, in ra ở cuối lần chạy (xem conftest.py).
REQUESTS = sha256()
REQUESTS_EMPTY = REQUESTS.hexdigest()

OWNER_EMAIL = "chu@example.com"
START = datetime(2026, 1, 1, 5, tzinfo=UTC)
# Trình duyệt chưa nói múi giờ thì coi như đang ở Việt Nam, giống bản chạy thật.
HANOI = zone_or(ZoneInfo("Asia/Ho_Chi_Minh"))


@dataclass
class FakeClock:
    current: datetime = START
    # 0 thì đứng yên cho tới khi test tự đẩy.
    step: timedelta = timedelta(seconds=1)

    def now(self) -> datetime:
        self.current += self.step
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


def database_at(db: Path) -> Path | str:
    """Có SYSTHINK_TEST_POSTGRES thì mỗi "file" là một schema riêng trên Postgres đó."""
    server = os.environ.get("SYSTHINK_TEST_POSTGRES")
    if server is None:
        return db
    schema = f"t{sha256(str(db).encode()).hexdigest()[:20]}"
    engine = create_engine(server.replace("postgresql://", "postgresql+psycopg://"))
    with engine.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
    engine.dispose()
    return f"{server}?options=-csearch_path%3D{schema}"


def tracked_engine(db: Path) -> Engine:
    """Mọi engine được đóng sau mỗi test (xem conftest.py), để không còn kết nối treo."""
    ENGINES.append(make_engine(database_at(db)))
    return ENGINES[-1]


def alembic_config(db: Path) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.attributes["database"] = database_at(db)
    return config


def build_journal(db: Path, clock: FakeClock | None = None) -> Journal:
    command.upgrade(alembic_config(db), "head")
    store = SqlStore(tracked_engine(db), lambda: OWNER)
    return Journal(store, clock or FakeClock(), SequentialIds(), HANOI)


def build_test_app(
    db: Path, clock: FakeClock | None = None, *, zone_header: str | None = None
) -> FastAPI:
    journal = build_journal(db, clock)
    return create_app(journal, ["testserver", "localhost"], zone_header=zone_header)


@dataclass
class FakeMailer:
    sent: list[tuple[str, str]] = field(default_factory=list)
    notices: list[tuple[str, str]] = field(default_factory=list)
    letters: list[tuple[str, str]] = field(default_factory=list)
    broken: bool = False

    def send(self, email: str, subject: str, text: str, reply_to: str = "") -> None:
        if self.broken:
            raise MailError("Không gửi được thư.")
        if reply_to:
            self.letters.append((reply_to, text))
        elif code := re.search(r"\b\d{8}\b", text):
            self.sent.append((email, code[0]))
        else:
            self.notices.append((email, subject))


@dataclass
class Site:
    """App có đăng nhập, dùng chung một database cho mọi người, giống hệt bản chạy thật."""

    app: FastAPI
    access: Access
    clock: FakeClock
    mailer: FakeMailer


def build_site(
    db: Path,
    *,
    ip_header: str | None = None,
    country_header: str | None = None,
    zone_header: str | None = None,
) -> Site:
    command.upgrade(alembic_config(db), "head")
    engine, clock, ids, mailer = tracked_engine(db), FakeClock(), SequentialIds(), FakeMailer()
    codes, tokens = SequentialIds(), SequentialIds()
    access = Access(
        store=SqlStore(engine, lambda: ACCOUNTS),
        guests=SqlStore(engine, lambda: GUESTS),
        census=SqlCensus(engine),
        clock=clock,
        ids=ids,
        mailer=mailer,
        new_code=lambda: codes.new_id().removeprefix("id-").zfill(8),
        new_token=lambda: f"token-{tokens.new_id()}",
        owner_email=OWNER_EMAIL,
        secret="x" * MIN_SECRET,
    )
    journal = Journal(SqlStore(engine, current_user), clock, ids, HANOI)
    headers = {
        "ip_header": ip_header,
        "country_header": country_header,
        "zone_header": zone_header,
    }
    app = create_app(journal, ["testserver", "localhost"], access, https=True, **headers)
    return Site(app, access, clock, mailer)
