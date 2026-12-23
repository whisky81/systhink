"""Nơi duy nhất ghép phần lõi với database, đồng hồ và ID thật."""

import os
from pathlib import Path

from fastapi import FastAPI

from systhink.adapters.database import SqlProblemRepository, make_engine
from systhink.adapters.system import SystemClock, UuidGenerator
from systhink.services.problems import ProblemService
from systhink.web.app import create_app


def build() -> FastAPI:
    path = Path(os.environ.get("SYSTHINK_DB", "data/systhink.db"))
    hosts = os.environ.get("SYSTHINK_HOSTS", "127.0.0.1,localhost").split(",")
    repository = SqlProblemRepository(make_engine(path))
    return create_app(ProblemService(repository, SystemClock(), UuidGenerator()), hosts)
