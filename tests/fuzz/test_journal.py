"""Dùng app theo thứ tự bất kỳ, với SQLite thật: xuất ra lúc nào cũng nhập lại được y nguyên."""

from pathlib import Path
from tempfile import mkdtemp
from typing import cast

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, precondition, rule
from pydantic import TypeAdapter
from sqlalchemy import Engine

from systhink.adapters.database import metadata
from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Level, Outcome
from systhink.domain.note import LESSONS
from systhink.domain.snapshot import Snapshot
from systhink.domain.text import InvalidTitleError, clean_text
from systhink.services.journal import ChangePlan, Journal, NoteDraft
from systhink.web.pages import read_snapshot
from tests.support import ENGINES, START, FakeClock, SequentialIds, build_journal

FOLDER = Path(mkdtemp(prefix="systhink-fuzz-"))
TEXT = st.text(max_size=20)


def make(name: str) -> tuple[Journal, Engine]:
    return build_journal(FOLDER / name), ENGINES.pop()


journal, engine = make("app.db")
other, other_engine = make("other.db")


def wipe(target: Engine) -> None:
    with target.begin() as connection:
        for table in reversed(metadata.sorted_tables):
            connection.execute(table.delete())


class Diary(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        wipe(engine)
        self.clock = cast(FakeClock, journal.clock)
        self.clock.current = START
        cast(SequentialIds, journal.ids).issued.clear()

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
    @rule(data=st.data(), level=st.sampled_from(Level), days=st.integers(1, 9), action=TEXT)
    def begin(self, data: st.DataObject, level: Level, days: int, action: str) -> None:
        view = data.draw(st.sampled_from(journal.problems()))
        try:
            journal.start_change(view.problem.id, ChangePlan(action, level, days))
        except RuleViolationError:
            assert journal.problem(view.problem.id).changes == view.changes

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

    def teardown(self) -> None:
        before = journal.export()
        wipe(other_engine)
        other.restore(read_snapshot(TypeAdapter(Snapshot).dump_json(before)))
        assert other.export() == before, "nhập lại không ra đúng dữ liệu cũ"


TestDiary = Diary.TestCase
TestDiary.settings = settings(max_examples=150, stateful_step_count=30)
