"""Nơi duy nhất ghép phần lõi với database, đồng hồ và ID thật."""

import os
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from sqlalchemy import Engine

from systhink.adapters.database import SqlCensus, SqlStore, make_engine
from systhink.adapters.mail import GmailMailer
from systhink.adapters.system import SystemClock, UuidGenerator, random_code, random_token
from systhink.services.access import ACCOUNTS, GUESTS, Access
from systhink.services.journal import Journal
from systhink.web.app import create_app
from systhink.web.hours import zone_or
from systhink.web.login import current_user
from systhink.web.place import NEW, address_of, place_of

THIS_MACHINE = {"127.0.0.1", "localhost"}
LOGIN_SETTINGS = (
    "SYSTHINK_OWNER_EMAIL",
    "SYSTHINK_SECRET",
    "SYSTHINK_GMAIL",
    "SYSTHINK_GMAIL_APP_PASSWORD",
)
# Vercel tự đặt các biến này: tên miền chính, tên miền của nhánh, tên miền của lần deploy.
VERCEL_HOSTS = ("VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL", "VERCEL_URL")


def database_of(settings: Mapping[str, str], *, direct: bool = False) -> Path | str:
    """direct: đi thẳng tới Postgres, không qua PgBouncer."""
    if settings.get("VERCEL"):
        known = {"DATABASE_URL", f"{NEW}DATABASE_URL"}
        for name in settings:
            if name.endswith("_DATABASE_URL") and name not in known:
                # Bỏ qua thì chủ app tưởng đã chuyển sang database đó rồi.
                raise RuntimeError(
                    f"App không đọc {name}. Muốn chuyển sang database đó thì nối lại nó với "
                    "Connection Name là NEW."
                )
    if address := address_of(settings, direct=direct):
        if settings.get("VERCEL") and not urlsplit(address).password:
            # Neon tạo bằng "OIDC tokens" thì địa chỉ không kèm mật khẩu, và app không nối được.
            raise RuntimeError(
                "DATABASE_URL không có mật khẩu. Hãy tạo lại database mà không chọn OIDC tokens."
            )
        return address
    if settings.get("VERCEL"):
        # Ổ đĩa của Vercel mất sau mỗi lần chạy. File SQLite ở đó sẽ âm thầm làm mất ghi chú.
        raise RuntimeError(
            "Trên Vercel phải nối một database Postgres (DATABASE_URL). Mở Storage, tạo Neon, "
            "nối vào project với môi trường Production, rồi bấm Redeploy."
        )
    return Path(settings.get("SYSTHINK_DB", "data/systhink.db"))


def hosts_of(settings: Mapping[str, str]) -> list[str]:
    hosts = settings.get("SYSTHINK_HOSTS", "127.0.0.1,localhost").split(",")
    return [*hosts, *(settings[name] for name in VERCEL_HOSTS if settings.get(name))]


def make_access(settings: Mapping[str, str], engine: Engine) -> Access:
    owner_email, secret, gmail, app_password = (settings[name] for name in LOGIN_SETTINGS)
    return Access(
        store=SqlStore(engine, lambda: ACCOUNTS),
        guests=SqlStore(engine, lambda: GUESTS),
        census=SqlCensus(engine),
        clock=SystemClock(),
        ids=UuidGenerator(),
        mailer=GmailMailer(gmail, app_password),
        new_code=random_code,
        new_token=random_token,
        owner_email=owner_email.strip().lower(),
        secret=secret,
    )


def build(settings: Mapping[str, str] = os.environ) -> FastAPI:
    hosts = hosts_of(settings)
    zone = ZoneInfo(settings.get("SYSTHINK_TZ", "Asia/Ho_Chi_Minh"))
    public = bool(settings.get("VERCEL")) or not THIS_MACHINE.issuperset(hosts)
    missing = [name for name in LOGIN_SETTINGS if not settings.get(name)]
    if missing and (public or len(missing) < len(LOGIN_SETTINGS)):
        # Thà không chạy còn hơn để ghi chú riêng ra Internet mà không ai hay.
        raise RuntimeError(f"Chưa đặt đủ phần đăng nhập, còn thiếu: {', '.join(missing)}.")
    engine, clock, ids = make_engine(database_of(settings)), SystemClock(), UuidGenerator()
    access = None if missing else make_access(settings, engine)
    journal = Journal(SqlStore(engine, current_user), clock, ids, zone_or(zone))
    # Có đăng nhập thì luôn đòi HTTPS. Không suy từ tên miền, vì đoán sai là cookie đi trần.
    # Vercel tự ghi đè header này. Ở nơi khác khách có thể tự bịa ra nó, nên không được tin.
    ip_header = "x-real-ip" if settings.get("VERCEL") else None
    return create_app(
        journal,
        hosts,
        access,
        https=access is not None,
        ip_header=ip_header,
        country_header="x-vercel-ip-country" if settings.get("VERCEL") else None,
        zone_header="x-vercel-ip-timezone" if settings.get("VERCEL") else None,
        place=place_of(settings),
    )
