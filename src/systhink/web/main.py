"""Nơi duy nhất ghép phần lõi với database, đồng hồ và ID thật."""

import os
from collections.abc import Mapping
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI

from systhink.adapters.database import SqlStore, make_engine
from systhink.adapters.system import SystemClock, UuidGenerator
from systhink.services.access import Access
from systhink.services.journal import Journal
from systhink.web.app import create_app

THIS_MACHINE = {"127.0.0.1", "localhost"}


def build(settings: Mapping[str, str] = os.environ) -> FastAPI:
    path = Path(settings.get("SYSTHINK_DB", "data/systhink.db"))
    hosts = settings.get("SYSTHINK_HOSTS", "127.0.0.1,localhost").split(",")
    zone = ZoneInfo(settings.get("SYSTHINK_TZ", "Asia/Ho_Chi_Minh"))
    password_hash = settings.get("SYSTHINK_PASSWORD_HASH", "")
    public = not THIS_MACHINE.issuperset(hosts)
    if public and not password_hash:
        # Thà không chạy còn hơn để ghi chú riêng ra Internet mà không ai hay.
        raise RuntimeError("SYSTHINK_HOSTS có tên miền ngoài nên phải đặt SYSTHINK_PASSWORD_HASH.")
    clock = SystemClock()
    access = Access(password_hash, clock) if password_hash else None
    journal = Journal(SqlStore(make_engine(path)), clock, UuidGenerator(), zone)
    return create_app(journal, hosts, access, https=public)
