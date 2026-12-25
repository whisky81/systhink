"""Dùng app theo thứ tự bất kỳ, với SQLite thật: xuất ra lúc nào cũng nhập lại được y nguyên."""

from pathlib import Path
from tempfile import mkdtemp
from typing import cast

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, precondition, rule
from pydantic import TypeAdapter
from sqlalchemy import Engine

from systhink.adapters.database import PARTS, metadata
from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Level, Outcome
from systhink.domain.note import LESSONS
from systhink.domain.snapshot import Snapshot
from systhink.domain.system_map import Relation
from systhink.domain.text import InvalidTitleError, clean_text
from systhink.domain.wiki import key
from systhink.services.journal import ChangePlan, Journal, NoteDraft
from systhink.services.maps import Maps
from systhink.services.notebook import Notebook
from systhink.web.pages import read_snapshot
from tests.support import ENGINES, START, FakeClock, SequentialIds, build_journal

FOLDER = Path(mkdtemp(prefix="systhink-fuzz-"))
TEXT = st.text(max_size=20)


def make(name: str) -> tuple[Journal, Engine]:
    return build_journal(FOLDER / name), ENGINES.pop()


journal, engine = make("app.db")
maps = Maps(journal.store, journal.ids)
other, other_engine = make("other.db")


def wipe(target: Engine) -> None:
    with target.begin() as connection:
        for table in reversed(metadata.sorted_tables):
            connection.execute(table.delete())


class FromEmpty(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        wipe(engine)
        self.clock = cast(FakeClock, journal.clock)
        self.clock.current = START
        cast(SequentialIds, journal.ids).issued.clear()

    def teardown(self) -> None:
        before = journal.export()
        # Đọc cả chín bảng trong một câu phải ra đúng thứ đọc từng bảng một.
        assert before == Snapshot(*(tuple(journal.store.all(kind)) for kind in PARTS.values()))
        wipe(other_engine)
        other.restore(read_snapshot(TypeAdapter(Snapshot).dump_json(before)))
        assert other.export() == before, "nhập lại không ra đúng dữ liệu cũ"


class Diary(FromEmpty):
    @rule(title=st.text(min_size=1, max_size=20), now=st.booleans())
    def new_problem(self, title: str, now: bool) -> None:
        try:
            journal.create_problem(title, now)
        except InvalidTitleError:
            assert not clean_text(title).split(), "từ chối một tên hợp lệ"

    @precondition(lambda _: journal.problems())
    @rule(data=st.data(), what=TEXT, before=TEXT)
    def happens_again(self, data: st.DataObject, what: str, before: str) -> None:
        view = data.draw(st.sampled_from(journal.problems()))
        journal.record_event(view.problem.id, what, before)
        after = journal.problem(view.problem.id)
        assert after.problem.closed_at is None, "chuyện đã quay lại mà vấn đề vẫn đóng"
        assert len(after.events) == len(view.events) + 1

    @precondition(lambda _: journal.problems())
    @rule(
        data=st.data(),
        level=st.none() | st.sampled_from(Level),
        days=st.integers(1, 9),
        action=TEXT,
    )
    def begin(self, data: st.DataObject, level: Level | None, days: int, action: str) -> None:
        view = data.draw(st.sampled_from(journal.problems()))
        try:
            journal.start_change(view.problem.id, ChangePlan(action, level, days))
        except RuleViolationError:
            assert journal.problem(view.problem.id).changes == view.changes

    @precondition(lambda _: any(view.running for view in journal.problems()))
    @rule(data=st.data())
    def begin_again(self, data: st.DataObject) -> None:
        going = [view.running for view in journal.problems() if view.running]
        old = data.draw(st.sampled_from(going))
        again = journal.restart_change(old.intervention.id)
        fresh = journal.problem(again.problem_id).running
        assert fresh is not None
        assert (fresh.days_planned, fresh.can_review) == (old.days_planned, False)

    @precondition(lambda _: journal.export().interventions)
    @rule(data=st.data(), done=st.booleans())
    def check_in(self, data: st.DataObject, done: bool) -> None:
        change = data.draw(st.sampled_from(journal.export().interventions))
        try:
            journal.check_in(change.id, journal.today(), done)
        except RuleViolationError:
            assert not change.running

    @precondition(lambda _: journal.export().interventions)
    @rule(data=st.data(), outcome=st.sampled_from(Outcome), learned=TEXT)
    def judge(self, data: st.DataObject, outcome: Outcome, learned: str) -> None:
        change = data.draw(st.sampled_from(journal.export().interventions))
        try:
            journal.review_change(change.id, outcome, learned)
        except RuleViolationError:
            assert change in journal.export().interventions

    @precondition(lambda _: journal.problems())
    @rule(data=st.data(), amount=st.none() | st.integers(0, 10**9))
    def quick_fix(self, data: st.DataObject, amount: int | None) -> None:
        view = data.draw(st.sampled_from(journal.problems()))
        journal.use_quick_fix(view.problem.id, journal.today(), amount)

    @precondition(lambda _: journal.problems())
    @rule(data=st.data())
    def close(self, data: st.DataObject) -> None:
        view = data.draw(st.sampled_from(journal.problems()))
        try:
            journal.close_problem(view.problem.id)
        except RuleViolationError:
            assert view.running or view.problem.closed_at, "từ chối đóng mà không có lý do"
            assert journal.problem(view.problem.id).problem == view.problem

    @rule(data=st.data(), body=TEXT, lesson=st.none() | st.sampled_from(sorted(LESSONS)))
    def note(self, data: st.DataObject, body: str, lesson: int | None) -> None:
        changes = journal.export().interventions
        link = data.draw(st.none() | st.sampled_from(changes)) if changes else None
        links = (link.problem_id, link.id) if link else (None, None)
        try:
            written = journal.write_note(NoteDraft(body, lesson, *links))
        except RuleViolationError:
            return
        assert written in journal.notes(written.body), "tìm bằng chính nội dung mà không ra"

    @rule(days=st.integers(1, 9))
    def wait(self, days: int) -> None:
        self.clock.skip(days)
        for view in journal.problems():
            # Có thay đổi đang thử thì mới có gì để so. Quãng trước không bao giờ dài hơn quãng sau.
            assert (view.running is None) == (view.since is None)
            if view.since and view.before:
                assert 0 < view.before.days <= view.since.days
                assert view.before.times + view.since.times <= len(view.events)


TestDiary = Diary.TestCase
TestDiary.settings = settings(max_examples=150, stateful_step_count=30)


class Drawing(FromEmpty):
    """Tách khỏi Diary, vì gộp chung thì quá ít chuỗi đi tới một bản đồ có nhiều mũi tên."""

    def __init__(self) -> None:
        super().__init__()
        for title in ("một", "hai"):
            journal.create_problem(title)

    @rule(data=st.data(), name=st.sampled_from("abcABC"), stock=st.booleans())
    def draw_node(self, data: st.DataObject, name: str, stock: bool) -> None:
        problem = data.draw(st.sampled_from(journal.problems())).problem
        names = {node.name.casefold() for node in maps.view(problem.id).system.nodes}
        try:
            maps.add_node(problem.id, name, stock)
        except RuleViolationError:
            assert name.casefold() in names
        else:
            assert name.casefold() not in names

    @precondition(lambda _: journal.export().map_nodes)
    @rule(data=st.data(), relation=st.sampled_from(Relation), delayed=st.booleans())
    def draw_link(self, data: st.DataObject, relation: Relation, delayed: bool) -> None:
        nodes = st.sampled_from(journal.export().map_nodes)
        source, target = data.draw(nodes), data.draw(nodes)
        before = maps.view(source.problem_id)
        try:
            maps.add_link(source.problem_id, source.id, target.id, relation, delayed)
        except RuleViolationError:
            assert maps.view(source.problem_id) == before
        else:
            after = maps.view(source.problem_id).reading
            assert source.problem_id == target.problem_id
            assert len(after.loops) >= len(before.reading.loops)
            assert relation is not Relation.FLOW or after == before.reading

    @precondition(lambda _: journal.export().map_nodes)
    @rule(data=st.data(), name=st.sampled_from("abcABC"), outward=st.booleans())
    def answer(self, data: st.DataObject, name: str, outward: bool) -> None:
        """Trả lời một trong hai câu hỏi trên bản đồ. Tên đã có thì phải nối vào đúng mục đó."""
        about = data.draw(st.sampled_from(journal.export().map_nodes))
        before = maps.view(about.problem_id)
        known = {node.name.casefold(): node for node in before.system.nodes}
        try:
            node = maps.tie(about.problem_id, name, Relation.MORE, about.id, outward=outward)
        except RuleViolationError:
            assert maps.view(about.problem_id) == before, "bị từ chối mà bản đồ vẫn đổi"
            return
        assert node == known.get(name.casefold(), node), "gõ lại tên cũ mà ra một mục khác"
        ends = (about.id, node.id) if outward else (node.id, about.id)
        assert ends in {
            (o.source_id, o.target_id) for o in maps.view(about.problem_id).system.links
        }

    @precondition(lambda _: journal.export().map_nodes)
    @rule(data=st.data(), body=st.sampled_from(["", "[[a]]"]))
    def note_here(self, data: st.DataObject, body: str) -> None:
        node = data.draw(st.sampled_from(journal.export().map_nodes))
        note = journal.write_note(NoteDraft(f"- {body}", node_id=node.id))
        assert [place.node for place in maps.places_of(note.id)] == [node]

    @precondition(lambda _: journal.notes() and journal.export().map_nodes)
    @rule(data=st.data())
    def pin(self, data: st.DataObject) -> None:
        node = data.draw(st.sampled_from(journal.export().map_nodes))
        note = data.draw(st.sampled_from(journal.notes()))
        assert maps.pin(node.id, note.id) == maps.pin(node.id, note.id), "gắn hai lần ra hai"

    @precondition(lambda _: journal.export().pins)
    @rule(data=st.data())
    def unpin(self, data: st.DataObject) -> None:
        pin = data.draw(st.sampled_from(journal.export().pins))
        maps.unpin(pin.id)
        assert journal.note(pin.note_id), "gỡ ghi chú khỏi mục mà mất luôn ghi chú"

    @precondition(lambda _: journal.notes())
    @rule(data=st.data())
    def erase_note(self, data: st.DataObject) -> None:
        note = data.draw(st.sampled_from(journal.notes()))
        systems = [card.view.system for card in maps.systems()]
        journal.delete_note(note.id)
        assert [card.view.system for card in maps.systems()] == systems, "xóa ghi chú mà mất mục"

    @precondition(lambda _: journal.export().map_nodes)
    @rule(data=st.data())
    def erase_node(self, data: st.DataObject) -> None:
        node, notes = data.draw(st.sampled_from(journal.export().map_nodes)), journal.notes()
        maps.remove_node(node.id)
        assert node not in journal.export().map_nodes
        assert journal.notes() == notes, "xóa mục mà mất ghi chú"

    @precondition(lambda _: len(journal.problems()) > 1)
    @rule(data=st.data())
    def erase_problem(self, data: st.DataObject) -> None:
        view, notes = data.draw(st.sampled_from(journal.problems())), journal.notes()
        journal.delete_problem(view.problem.id)
        assert [n.id for n in journal.notes()] == [n.id for n in notes], "xóa vấn đề mất ghi chú"
        assert all(node.problem_id != view.problem.id for node in journal.export().map_nodes)


TestDrawing = Drawing.TestCase
TestDrawing.settings = settings(max_examples=100, stateful_step_count=25)


NAMES = ["a", "A", "Á", "b", "c d", "C  D"]
BODIES = st.lists(st.sampled_from([*(f"[[{n}]]" for n in NAMES), "`[[a]]`", "[[b|x]]", "#t", "x"]))


class Linking(FromEmpty):
    """Đổi tên, xóa và viết lại theo mọi thứ tự mà không liên kết nào bị lạc."""

    @rule(title=st.sampled_from(["", *NAMES]), body=BODIES)
    def write(self, title: str, body: list[str]) -> None:
        try:
            journal.write_note(NoteDraft(" ".join(["-", *body]), title=title))
        except RuleViolationError:
            assert key(title) in {key(note.title) for note in journal.notes()}

    @precondition(lambda _: journal.notes())
    @rule(data=st.data(), title=st.sampled_from(["", *NAMES]))
    def rename(self, data: st.DataObject, title: str) -> None:
        note = data.draw(st.sampled_from(journal.notes()))
        book = Notebook(journal)
        before = {m.note.id for m in book.page(note.id).mentions}
        try:
            journal.rewrite_note(note.id, note.body, note.lesson, title)
        except RuleViolationError:
            assert journal.note(note.id) == note
            return
        after = {m.note.id for m in book.page(note.id).mentions}
        assert not title or before <= after, "đổi tên làm mất liên kết"

    @precondition(lambda _: journal.notes())
    @rule(data=st.data())
    def erase(self, data: st.DataObject) -> None:
        note = data.draw(st.sampled_from(journal.notes()))
        journal.delete_note(note.id)
        assert all(note.id not in link for link in Notebook(journal).graph().links)


TestLinking = Linking.TestCase
TestLinking.settings = settings(max_examples=100, stateful_step_count=20)
