from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from systhink.adapters.database import make_engine
from tests.support import alembic_config, build_journal

ALL = {
    "problem",
    "event",
    "intervention",
    "check_in",
    "quick_fix_use",
    "map_link",
    "map_node",
    "note",
}


def tables(db: Path) -> set[str]:
    engine = make_engine(db)
    names = set(inspect(engine).get_table_names())
    engine.dispose()
    return names - {"alembic_version"}


def test_up_down_up(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    config = alembic_config(db)
    command.upgrade(config, "head")
    assert tables(db) == ALL
    command.downgrade(config, "base")
    assert tables(db) == set()
    command.upgrade(config, "head")
    assert tables(db) == ALL


def test_models_match_migrations(tmp_path: Path) -> None:
    config = alembic_config(tmp_path / "app.db")
    command.upgrade(config, "head")
    command.check(config)


def test_database_itself_rejects_empty_title(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    command.upgrade(alembic_config(db), "head")
    engine = make_engine(db)
    insert = text("INSERT INTO problem (id, title, created_at) VALUES ('x', '', '2026')")
    with pytest.raises(IntegrityError, match="ck_problem_title_not_empty"), engine.begin() as conn:
        conn.execute(insert)
    engine.dispose()


def test_upgrade_keeps_problems_from_phase_zero(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    command.upgrade(alembic_config(db), "0001")
    engine = make_engine(db)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO problem (id, title, created_at) "
                "VALUES ('a', 'x', '2026-01-01T00:00:00+00:00')"
            )
        )
    engine.dispose()
    [view] = build_journal(db).problems()
    assert (view.problem.id, view.problem.purpose, view.problem.closed_at) == ("a", "", None)
