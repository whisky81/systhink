"""Database có thể ở rất xa: từ Singapore sang Mỹ, mỗi lượt hỏi mất hơn 200 ms.

Ở đây đếm lượt chứ không đếm giây, vì số lượt thì máy nào chạy cũng như nhau. Trên Postgres đếm
đúng số lần chờ trả lời, tính cả BEGIN và COMMIT mà code không nhìn thấy.
"""

import socket
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from psycopg import pq
from sqlalchemy import Engine, event

from systhink.services.journal import NoteDraft
from tests.security.world import Address, World, addresses, build_world
from tests.support import build_journal

# Một lượt cho phiên đăng nhập và người của nó, một lượt cho mọi thứ người đó đã viết.
ENOUGH = 2
MORE = {
    # Số liệu, danh sách người, luật đăng ký, phiên, mã, ai và bao nhiêu khách đang mở app.
    "/admin": 8,
    "/admin/live": 3,
}


class Trips:
    """Đếm số lần app phải chờ database trả lời."""

    def __init__(self, engine: Engine) -> None:
        self.far = engine.dialect.name == "postgresql"
        self.sent: list[str] = []
        self.open: list[Any] = []
        self.log = tempfile.TemporaryFile()  # noqa: SIM115
        event.listen(engine, "connect", self._watch)
        event.listen(engine, "before_cursor_execute", self._note)
        # Kết nối đã mở từ trước thì chưa được theo dõi.
        engine.dispose()

    def _watch(self, connection: Any, _record: Any) -> None:
        self.open.append(connection)
        if self.far:
            connection.pgconn.trace(self.log.fileno())
            connection.pgconn.set_trace_flags(pq.Trace.SUPPRESS_TIMESTAMPS)

    def _note(self, _connection: Any, _cursor: Any, statement: str, *_: Any) -> None:
        self.sent.append(statement)

    def forget(self) -> None:
        self.sent.clear()
        self.log.truncate(0)

    def count(self) -> int:
        if not self.far:
            return sum(not one.startswith(("BEGIN", "PRAGMA")) for one in self.sent)
        self.log.seek(0)
        return self.log.read().count(b"ReadyForQuery")

    def cut(self) -> None:
        """Database ngủ thì mọi kết nối để dành đều đứt, mà app chưa hay biết."""
        for connection in self.open:
            if self.far:
                with socket.fromfd(connection.fileno(), socket.AF_INET, socket.SOCK_STREAM) as line:
                    line.shutdown(socket.SHUT_RDWR)
            else:
                connection.close()
        self.open.clear()


@pytest.fixture
def world(tmp_path: Path) -> World:
    return build_world(tmp_path / "app.db")


@pytest.fixture
def trips(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[Trips]:
    found = Trips(world.engine)
    # Mỗi phút có một trang phải ghi lại "vừa thấy người này". Để việc đó xong trước khi đếm.
    for person in world.people.values():
        person.get("/notes")
    monkeypatch.setattr(world.site.clock, "now", lambda: world.site.clock.current)
    yield found
    found.log.close()


def test_every_page_asks_the_database_twice_at_most(world: World, trips: Trips) -> None:
    pages = [one for one in addresses(world.site) if one.reads]
    assert len(pages) > 30
    asked = {}
    for page in pages:
        who = "chủ app" if page.path.startswith("/admin") else "An"
        trips.forget()
        answer = world.ask(who, page)
        assert answer.status_code < 400, page
        asked[page.path] = trips.count()
        # Mở trang thì không giữ quyền ghi, nên không ai phải đợi ai.
        assert "BEGIN IMMEDIATE" not in trips.sent, page
    assert {path: n for path, n in asked.items() if n > MORE.get(path, ENOUGH)} == {}


def test_a_visitor_reads_lessons_without_the_database(world: World, trips: Trips) -> None:
    for path in ("/", "/lessons", "/lessons/5", "/simulate"):
        trips.forget()
        assert world.ask("khách", Address("GET", path, ())).status_code == 200
        assert trips.count() == 0, path


def test_a_connection_that_died_overnight_is_not_an_error(world: World, trips: Trips) -> None:
    an = world.people["An"]
    trips.cut()
    assert an.get("/notes").status_code == 200
    # Lần ghi cũng vậy, và chỉ ghi đúng một lần.
    before = len(an.get("/api/notes").json())
    trips.cut()
    made = an.post("/api/notes", json={"body": "sau khi ngủ dậy"})
    assert made.status_code == 201
    assert len(an.get("/api/notes").json()) == before + 1


def test_a_page_never_shows_what_it_read_before_a_change(tmp_path: Path) -> None:
    store = (journal := build_journal(tmp_path / "app.db")).store
    with store.page():
        assert journal.notes() == []
        note = journal.write_note(NoteDraft("vừa viết"))
        assert journal.notes() == [note]
        journal.delete_note(note.id)
        assert journal.notes() == []
