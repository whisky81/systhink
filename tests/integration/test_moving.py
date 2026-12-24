"""Chuyển sang database mới: chép đủ, tự so lại, và không bao giờ sửa database cũ."""

from itertools import batched
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from sqlalchemy import Engine, Row, select

from systhink import tools
from systhink.adapters import moving
from systhink.adapters.database import metadata
from systhink.adapters.moving import MovingError, move
from systhink.services.journal import NoteDraft
from tests.security.world import MARK, SAME_SITE, World, browser, build_world
from tests.support import ENGINES, alembic_config, build_journal, build_site, tracked_engine


@pytest.fixture
def world(tmp_path: Path) -> World:
    """An có đủ mọi loại dữ liệu, và vài người khác cũng đang dùng app."""
    return build_world(tmp_path / "old.db")


@pytest.fixture
def new(tmp_path: Path) -> Engine:
    build_site(tmp_path / "new.db")
    return ENGINES[-1]


def everything(engine: Engine) -> dict[str, list[Row[Any]]]:
    with engine.connect() as connection:
        return {
            table.name: list(connection.execute(select(table).order_by(table.c.seq)))
            for table in metadata.sorted_tables
        }


def test_everything_moves_and_the_old_one_is_untouched(world: World, new: Engine) -> None:
    before = everything(world.engine)
    count = move(world.engine, new)
    assert everything(new) == before == everything(world.engine)
    assert count == sum(map(len, before.values()))
    # Đối chứng: phép thử này có chạm tới những bảng quan trọng.
    assert all(before[name] for name in ("note", "problem", "map_link", "member", "login_session"))
    # Lần deploy sau không chép thêm lần nữa.
    assert move(world.engine, new) is None
    assert everything(new) == before


def test_people_go_on_as_if_nothing_happened(world: World, tmp_path: Path) -> None:
    site = build_site(tmp_path / "new.db")
    new = ENGINES[-1]
    move(world.engine, new)
    # Cookie cũ vẫn dùng được, nên không ai phải đăng nhập lại.
    an = browser(site)
    an.cookies = world.people["An"].cookies
    page = an.get("/notes", headers=SAME_SITE)
    assert (page.status_code, MARK in page.text) == (200, True)
    # Dòng mới xếp sau mọi dòng đã chép. Postgres giữ số thứ tự ở chỗ khác, nên phải báo cho nó.
    build_journal(tmp_path / "new.db").write_note(NoteDraft("viết ở nhà mới"))
    *copied, last = everything(new)["note"]
    assert last.body == "viết ở nhà mới"
    assert copied
    assert last.seq > max(row.seq for row in copied)


def test_a_database_in_use_is_never_touched(world: World, tmp_path: Path) -> None:
    build_journal(tmp_path / "new.db").write_note(NoteDraft("đang dùng"))
    before = everything(ENGINES[-1])
    assert move(world.engine, ENGINES[-1]) is None
    assert everything(ENGINES[-1]) == before


def test_a_copy_that_differs_is_undone(
    world: World, new: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def lossy(rows: Any, size: int, *, strict: bool) -> list[Any]:
        """Đánh rơi dòng cuối cùng của mỗi bảng."""
        kept = list(rows)[:-1]
        return list(batched(kept, size, strict=strict))

    monkeypatch.setattr(moving, "batched", lossy)
    with pytest.raises(MovingError, match="không khớp"):
        move(world.engine, new)
    assert not any(everything(new).values())


@pytest.mark.parametrize("version", ["0009", None])
def test_databases_with_different_tables_are_refused(
    new: Engine, tmp_path: Path, version: str | None
) -> None:
    if version:
        command.upgrade(alembic_config(tmp_path / "old.db"), version)
    with pytest.raises(MovingError, match=version or "chưa có bảng"):
        move(tracked_engine(tmp_path / "old.db"), new)


def test_the_build_moves_only_when_there_is_a_new_home(
    world: World,
    new: Engine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    engines = {"postgresql://cu-di-thang": world.engine, "postgresql://moi": new}
    monkeypatch.setattr(tools, "make_engine", engines.__getitem__)
    monkeypatch.setenv("DATABASE_URL", "postgresql://cu")
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", "postgresql://cu-di-thang")
    assert tools.main(["move"]) == 0
    assert "Không có database nào cần chuyển" in capsys.readouterr().out
    monkeypatch.setenv("NEW_DATABASE_URL", "postgresql://moi")
    assert tools.main(["move"]) == 0
    assert "khớp từng dòng" in capsys.readouterr().out
    assert tools.main(["move"]) == 0
    assert "đã có dữ liệu" in capsys.readouterr().out


def test_a_failed_move_stops_the_build(
    world: World,
    new: Engine,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    engines = {"trống": tracked_engine(tmp_path / "empty.db"), "cũ": world.engine, "mới": new}
    monkeypatch.setattr(tools, "make_engine", engines.__getitem__)
    monkeypatch.setenv("NEW_DATABASE_URL", "mới")
    monkeypatch.setenv("DATABASE_URL", "trống")
    assert tools.main(["move"]) == 1
    assert "khác phiên bản bảng" in capsys.readouterr().err
    # Chép mỗi dòng hai lần thì database từ chối. Lời từ chối đó có chữ của người dùng.
    twice = lambda rows, size, strict: [one := list(rows), one][: 2 * bool(one)]  # noqa: E731
    monkeypatch.setattr(moving, "batched", twice)
    monkeypatch.setenv("DATABASE_URL", "cũ")
    assert tools.main(["move"]) == 1
    said = capsys.readouterr()
    assert "Không chép được (IntegrityError)" in said.err
    assert "example.com" not in said.err + said.out
    assert not any(everything(new).values())
