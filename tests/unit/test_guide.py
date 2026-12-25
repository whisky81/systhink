from datetime import UTC, date, datetime, timedelta

import pytest

from systhink.domain.guide import Step, next_step
from systhink.domain.intervention import Intervention, Level, Outcome
from systhink.domain.pattern import Event
from systhink.domain.problem import Problem

NOW = datetime(2026, 1, 5, tzinfo=UTC)
TODAY, DUE = date(2026, 1, 5), date(2026, 1, 19)
OPEN = Problem("p", "Hết tiền", NOW)
BLANK, SEEN = Event("e1", "p", NOW), Event("e2", "p", NOW, "", "vừa đi ăn về")
RUNNING = Intervention("i", "p", Level.HABIT, TODAY, DUE)
PAST = Intervention("j", "p", Level.HABIT, TODAY, DUE, Outcome.WORKED)
FAILED = Intervention("k", "p", Level.HABIT, TODAY, DUE, Outcome.FAILED)


@pytest.mark.parametrize(
    ("events", "changes", "drawn", "today", "step"),
    [
        # Chưa lần nào có manh mối thì nhìn lại trước đã. Có một lần là đi tiếp được.
        ([BLANK], [], False, TODAY, Step.LOOK),
        ([Event("e3", "p", NOW, "x", "  ")], [], False, TODAY, Step.LOOK),
        ([BLANK, SEEN], [], False, TODAY, Step.DRAW),
        # Vẽ thẳng từ trang Hệ thống thì chưa có lần nào xảy ra để nhìn.
        ([], [], False, TODAY, Step.DRAW),
        ([SEEN], [], True, TODAY, Step.TRY),
        # Không nhớ gì mà đã vẽ rồi thì đi tiếp, không bị hỏi lại câu vừa bỏ qua.
        ([BLANK], [], True, TODAY, Step.TRY),
        ([SEEN], [FAILED], True, TODAY, Step.TRY),
        ([SEEN], [PAST, FAILED], True, TODAY, Step.TRY),
        # Thay đổi gần nhất có tác dụng thì nói ra điều đó, kể cả khi chưa vẽ hay chưa ghi manh mối.
        ([SEEN], [PAST], True, TODAY, Step.WORKED),
        ([BLANK], [FAILED, PAST], False, DUE, Step.WORKED),
        # Đang thử thì chỉ còn giữ nhịp cho tới hẹn, dù phần trước có bỏ trống.
        ([BLANK], [PAST, RUNNING], False, TODAY, Step.KEEP),
        ([SEEN], [RUNNING], True, date(2026, 1, 18), Step.KEEP),
        ([SEEN], [RUNNING], True, DUE, Step.JUDGE),
    ],
)
def test_there_is_always_one_thing_to_do_next(
    events: list[Event], changes: list[Intervention], drawn: bool, today: date, step: Step
) -> None:
    seen = {"last_seen": TODAY if events else None}
    assert next_step(OPEN, events, changes, drawn=drawn, today=today, **seen) is step
    closed = Problem("p", "Hết tiền", NOW, closed_at=NOW)
    assert next_step(closed, events, [PAST], drawn=drawn, today=today, **seen) is Step.REST


@pytest.mark.parametrize(
    ("last_seen", "step"),
    [(None, Step.WORKED), (DUE, Step.WORKED), (DUE + timedelta(days=1), Step.TRY)],
)
def test_when_it_comes_back_the_search_goes_on(last_seen: date | None, step: Step) -> None:
    later = DUE + timedelta(days=30)
    assert next_step(OPEN, [SEEN], [PAST], drawn=True, today=later, last_seen=last_seen) is step
