from pathlib import Path

import pytest
from alembic import command, op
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
    "pin",
    "member",
    "login_code",
    "login_session",
    "sign_up_rule",
    "owner_mail",
    "guest",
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
    insert = text(
        "INSERT INTO problem (user_id, id, title, created_at) VALUES ('a', 'x', '', '2026')"
    )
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


OLD_ROWS = [
    "INSERT INTO problem (id, title, created_at) VALUES ('p', 'x', '2026-01-01T00:00:00+00:00')",
    "INSERT INTO intervention (id, problem_id, level, started_on, review_on, one_time) "
    "VALUES ('i', 'p', '1', '2026-01-01', '2026-01-09', 0)",
    "INSERT INTO check_in (id, intervention_id, day, done) VALUES ('c', 'i', '2026-01-02', 1)",
    "INSERT INTO map_node (id, problem_id, name, stock) VALUES ('a', 'p', 'A', 1)",
    "INSERT INTO map_node (id, problem_id, name, stock) VALUES ('b', 'p', 'B', 0)",
    "INSERT INTO map_link (id, problem_id, source_id, target_id, relation, delayed) "
    "VALUES ('l', 'p', 'a', 'b', 'more', 0)",
]


def before_many_users(db: Path) -> None:
    command.upgrade(alembic_config(db), "0003")
    engine = make_engine(db)
    with engine.begin() as connection:
        for row in OLD_ROWS:
            connection.execute(text(row))
    engine.dispose()


def test_old_data_becomes_the_owners_and_can_go_back(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    before_many_users(db)
    after = build_journal(db).export()
    assert [node.name for node in after.map_nodes] == ["A", "B"]
    assert (after.check_ins[0].done, after.map_links[0].target_id) == (True, "b")
    command.downgrade(alembic_config(db), "0003")
    assert build_journal(db).export() == after


def test_a_failed_upgrade_loses_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "app.db"
    before_many_users(db)
    with monkeypatch.context() as broken:
        broken.setattr(op, "bulk_insert", lambda *_: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            command.upgrade(alembic_config(db), "head")
    assert len(build_journal(db).export().map_nodes) == 2


def test_does_not_go_back_when_others_have_data(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    build_journal(db)
    engine = make_engine(db)
    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO problem (user_id, id, title, created_at) VALUES ('b', 'x', 'x', '')")
        )
    engine.dispose()
    with pytest.raises(RuntimeError, match="nhiều người"):
        command.downgrade(alembic_config(db), "0003")


def test_removed_people_stay_locked_out_after_the_upgrade(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    command.upgrade(alembic_config(db), "0004")
    insert = "INSERT INTO member (user_id, id, email, added_at, removed_at) VALUES "
    engine = make_engine(db)
    with engine.begin() as connection:
        connection.execute(text(f"{insert} ('accounts', 'a', 'a@example.com', '2026', NULL)"))
        connection.execute(text(f"{insert} ('accounts', 'b', 'b@example.com', '2026', '2027')"))
    engine.dispose()

    def standings(column: str) -> list[str | None]:
        engine = make_engine(db)
        with engine.connect() as connection:
            rows = connection.execute(text(f"SELECT {column} FROM member ORDER BY id"))  # noqa: S608
            values = [row[0] for row in rows]
        engine.dispose()
        return values

    command.upgrade(alembic_config(db), "head")
    assert standings("standing") == ["active", "blocked"]
    command.downgrade(alembic_config(db), "0004")
    assert [bool(value) for value in standings("removed_at")] == [False, True]
