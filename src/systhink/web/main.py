"""Nơi duy nhất ghép phần lõi với database, đồng hồ và ID thật."""

import os
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI

from systhink.adapters.database import SqlStore, make_engine
from systhink.adapters.system import SystemClock, UuidGenerator
from systhink.services.journal import Journal
from systhink.web.app import create_app


def build() -> FastAPI:
    path = Path(os.environ.get("SYSTHINK_DB", "data/systhink.db"))
    hosts = os.environ.get("SYSTHINK_HOSTS", "127.0.0.1,localhost").split(",")
    zone = ZoneInfo(os.environ.get("SYSTHINK_TZ", "Asia/Ho_Chi_Minh"))
    store = SqlStore(make_engine(path))
    return create_app(Journal(store, SystemClock(), UuidGenerator(), zone), hosts)
