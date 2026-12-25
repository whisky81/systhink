from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Event

import pytest
from sqlalchemy.exc import IntegrityError

from systhink.domain.errors import RuleViolationError
from systhink.domain.guide import Step
from systhink.domain.intervention import Intervention, Level, Outcome
from systhink.domain.pattern import Spell
from systhink.domain.problem import Problem
from systhink.domain.snapshot import Snapshot
from systhink.services.journal import (
    ChangePlan,
    EditedElsewhereError,
    Found,
    Journal,
    NoteDraft,
    ProblemView,
)
from systhink.services.lookup import NotFoundError
from tests.support import FakeClock, build_journal

PLAN = ChangePlan("Chuyển tiền tự động", Level.HABIT, 14)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def journal(tmp_path: Path, clock: FakeClock) -> Journal:
    return build_journal(tmp_path / "app.db", clock)


def test_one_full_round(journal: Journal, clock: FakeClock) -> None:
    """Sáu bước của plan: sự kiện, khuôn mẫu, thay đổi, chờ, đánh giá, quay lại."""
    problem = journal.create_problem("Hết tiền", happened_now=True)
    first = journal.problem(problem.id).events[0]
    second = journal.record_event(problem.id, "lại hết", "vừa nhận lương")

    for _ in range(2):
        change = journal.start_change(problem.id, PLAN)
        journal.check_in(change.id, change.started_on, done=False)
        journal.check_in(change.id, change.started_on, done=True)
        view = journal.problem(problem.id).running
        assert view is not None
        assert (view.days_done, view.answers, view.can_review) == (1, {view.today: True}, False)
        with pytest.raises(RuleViolationError, match="Chưa hết độ trễ"):
            journal.review_change(change.id, Outcome.FAILED, "")
        clock.skip(14)
        view = journal.problem(problem.id).running
        assert view is not None
        assert (view.answers.get(view.today), view.can_review) == (None, True)
        journal.review_change(change.id, Outcome.FAILED, " tiêu trước khi chuyển ")

    after = journal.problem(problem.id)
    assert after.advice.minimum is Level.RULE
    assert [c.intervention.learned for c in after.changes] == ["tiêu trước khi chuyển"] * 2
    with pytest.raises(RuleViolationError, match="bậc mạnh hơn"):
        journal.start_change(problem.id, PLAN)

    # Đóng được cả khi có lần không nhớ ngay trước đó có gì.
    assert first.just_before == ""
    assert journal.close_problem(problem.id).closed_at is not None
    with pytest.raises(RuleViolationError, match="đã đóng"):
        journal.start_change(problem.id, PLAN)
    journal.record_event(problem.id, "")
    assert journal.problem(problem.id).problem.closed_at is None
    journal.delete_event(second.id)
    assert len(journal.problem(problem.id).events) == 2


def test_a_problem_can_be_renamed_closed_and_opened_again(journal: Journal) -> None:
    pid = journal.create_problem("Hết tien").id
    assert journal.rename_problem(pid, " Hết  tiền ").title == "Hết tiền"
    journal.close_problem(pid)
    assert journal.problem(pid).step is Step.REST
    journal.reopen_problem(pid)
    view = journal.problem(pid)
    assert (view.problem.title, view.problem.closed_at) == ("Hết tiền", None)


def test_what_happened_can_be_corrected_later(journal: Journal, clock: FakeClock) -> None:
    problem = journal.create_problem("x", happened_now=True)
    [event] = journal.problem(problem.id).events
    clock.skip(1)
    assert journal.explain_event(event.id, "a", "b").occurred_at == event.occurred_at
    earlier = event.occurred_at - timedelta(days=3)
    assert journal.explain_event(event.id, "a", "b", earlier).occurred_at == earlier
    with pytest.raises(RuleViolationError, match="chưa xảy ra"):
        journal.explain_event(event.id, "", "", clock.current + timedelta(days=1))
    [kept] = journal.problem(problem.id).events
    assert (kept.what, kept.just_before, kept.occurred_at) == ("a", "b", earlier)


def running(journal: Journal, problem_id: str) -> tuple[date | None, list[bool | None], bool]:
    """Có hỏi lại hôm qua không, từng ngày đã trả lời gì, và đã xong hẳn chưa."""
    view = journal.problem(problem_id).running
    assert view is not None
    assert len(view.days) == view.days_planned
    return view.missed_yesterday, [done for _, done in view.days], view.settled


def test_a_forgotten_day_is_asked_once_more(journal: Journal, clock: FakeClock) -> None:
    pid = journal.create_problem("x").id
    change = journal.start_change(pid, ChangePlan("y", None, 4))
    first = change.started_on
    # Mới bắt đầu hôm nay thì hôm qua chưa có gì để hỏi.
    assert running(journal, pid) == (None, [None] * 4, False)
    clock.skip(1)
    assert running(journal, pid) == (first, [None] * 4, False)
    journal.check_in(change.id, first, done=False)
    assert running(journal, pid) == (None, [False, None, None, None], False)
    clock.skip(3)
    # Chỉ hỏi lại hôm qua. Xa hơn thì khó ai nhớ chắc.
    assert running(journal, pid)[0] == first + timedelta(days=3)


def test_something_done_once_is_not_asked_again(journal: Journal, clock: FakeClock) -> None:
    pid = journal.create_problem("x").id
    change = journal.start_change(pid, ChangePlan("y", None, 3, one_time=True))
    journal.check_in(change.id, change.started_on, done=False)
    assert running(journal, pid) == (None, [False, None, None], False)
    journal.check_in(change.id, change.started_on, done=True)
    clock.skip(2)
    assert running(journal, pid) == (None, [True, None, None], True)


def test_a_change_never_done_starts_over(journal: Journal, clock: FakeClock) -> None:
    pid = journal.create_problem("x").id
    change = journal.start_change(pid, ChangePlan("y", None, 3))
    journal.check_in(change.id, change.started_on, done=True)
    clock.skip(5)
    assert journal.problem(pid).step is Step.JUDGE
    again = journal.restart_change(change.id)
    assert again.review_on - again.started_on == timedelta(days=3)
    assert journal.problem(pid).step is Step.KEEP
    # Những ngày của lần trước không tính vào lần này.
    assert running(journal, pid) == (None, [None] * 3, False)


def test_how_often_it_happened_before_and_since(journal: Journal, clock: FakeClock) -> None:
    pid = journal.create_problem("x", happened_now=True).id
    clock.skip(10)
    journal.record_event(pid, "")
    before = journal.problem(pid)
    assert (before.before, before.since) == (None, None)
    journal.start_change(pid, ChangePlan("y", None, 14))
    clock.skip(9)
    journal.record_event(pid, "")
    view = journal.problem(pid)
    assert (view.before, view.since) == (Spell(9, 1), Spell(9, 1))
    clock.skip(1)
    view = journal.problem(pid)
    assert (view.before, view.since) == (Spell(10, 1), Spell(10, 1))


def test_it_can_come_back_after_a_change_that_worked(journal: Journal, clock: FakeClock) -> None:
    def seen(view: ProblemView) -> tuple[Step, bool]:
        return view.step, view.returned

    pid = journal.create_problem("x", happened_now=True).id
    change = journal.start_change(pid, ChangePlan("y", None, 1))
    clock.skip(1)
    journal.record_event(pid, "")
    journal.review_change(change.id, Outcome.WORKED, "")
    assert seen(journal.problem(pid)) == (Step.WORKED, False)
    clock.skip(1)
    journal.record_event(pid, "")
    assert seen(journal.problem(pid)) == (Step.TRY, True)
    failed = journal.start_change(pid, ChangePlan("z", None, 1))
    clock.skip(1)
    journal.review_change(failed.id, Outcome.FAILED, "")
    # Không có tác dụng thì không phải là "quay lại".
    assert seen(journal.problem(pid)) == (Step.TRY, False)


def test_finding_a_problem_by_any_of_its_words(journal: Journal, clock: FakeClock) -> None:
    named, other = journal.create_problem("Hết tiền"), journal.create_problem("Ngủ muộn")
    journal.record_event(other.id, "xem phim", "cãi nhau vì tiền")
    other = journal.set_purpose(other.id, "Sáng dậy khỏe")
    change = journal.start_change(other.id, ChangePlan("Để điện thoại ngoài phòng", None, 1))
    clock.skip(1)
    journal.review_change(change.id, Outcome.FAILED, "phòng khách ồn")
    assert journal.find("tien") == [Found(other, "cãi nhau vì tiền"), Found(named)]
    for words, line in (
        ("phim", "xem phim"),
        ("DIEN thoai", "Để điện thoại ngoài phòng"),
        ("on khach", "phòng khách ồn"),
        ("khoe", "Sáng dậy khỏe"),
    ):
        assert journal.find(words) == [Found(other, line)]
    assert journal.find("không có đâu") == []


def test_without_a_level_the_gentlest_open_one_is_taken(journal: Journal, clock: FakeClock) -> None:
    pid, taken = journal.create_problem("x").id, []
    for _ in range(5):
        change = journal.start_change(pid, ChangePlan("y", None, 1))
        taken.append(change.level)
        clock.skip(1)
        journal.review_change(change.id, Outcome.FAILED, "")
    assert taken == [Level.AMOUNT, Level.AMOUNT, Level.HABIT, Level.HABIT, Level.RULE]


def test_the_second_request_waits_for_the_first(journal: Journal) -> None:
    """Dựng đúng tình huống xấu nhất thay vì trông chờ các luồng tình cờ chen nhau."""
    second_is_in = Event()

    def second() -> int:
        with journal.store.transaction() as tx:
            second_is_in.set()
            return len(tx.all(Problem))

    with ThreadPoolExecutor(1) as pool:
        with journal.store.transaction() as tx:
            assert tx.all(Problem) == []
            waiting = pool.submit(second)
            assert not second_is_in.wait(1)
            tx.add(Problem("p", "x", datetime(2026, 1, 1, tzinfo=UTC)))
        assert waiting.result(10) == 1


def test_two_requests_at_once_cannot_break_the_limit(journal: Journal) -> None:
    """Không có BEGIN IMMEDIATE thì các luồng cùng đọc thấy còn chỗ rồi cùng ghi."""
    ids = [journal.create_problem(f"vấn đề {n}").id for n in range(12)]

    def attempt(problem_id: str) -> bool:
        try:
            journal.start_change(problem_id, PLAN)
        except RuleViolationError:
            return False
        return True

    with ThreadPoolExecutor(12) as pool:
        results = list(pool.map(attempt, ids))
    assert sum(results) == 3
    assert sum(i.running for i in journal.export().interventions) == 3


def test_a_database_error_does_not_print_what_people_wrote(journal: Journal) -> None:
    same = Problem("p", "BIMAT", datetime(2026, 1, 1, tzinfo=UTC))
    with pytest.raises(IntegrityError) as error, journal.store.transaction() as tx:  # noqa: PT012
        tx.add(same)
        tx.add(same)
    assert "BIMAT" not in str(error.value)


def test_failed_operation_leaves_nothing_behind(journal: Journal) -> None:
    before = journal.export()
    with pytest.raises(NotFoundError):
        journal.record_event("không có", "x")
    twice = Problem("p", "x", datetime(2026, 1, 1, tzinfo=UTC))
    with pytest.raises(IntegrityError), journal.store.transaction() as tx:  # noqa: PT012
        tx.add(twice)
        tx.add(twice)
    assert journal.export() == before


def test_today_is_the_users_today(journal: Journal, clock: FakeClock) -> None:
    clock.current = datetime(2026, 3, 1, 16, 59, 0, tzinfo=UTC)
    assert journal.today() == date(2026, 3, 1)
    clock.current = datetime(2026, 3, 1, 17, 0, 0, tzinfo=UTC)
    assert journal.today() == date(2026, 3, 2)


def test_time_limits(journal: Journal, clock: FakeClock) -> None:
    problem = journal.create_problem("x")
    with pytest.raises(RuleViolationError, match="chưa xảy ra"):
        journal.record_event(problem.id, "", "", clock.current + timedelta(hours=1))
    with pytest.raises(RuleViolationError, match="quá xa"):
        journal.record_event(problem.id, "", "", datetime(1, 1, 1, tzinfo=UTC))
    for day in (date(1969, 12, 31), journal.today() + timedelta(days=1)):
        with pytest.raises(RuleViolationError, match="hôm nay hoặc trước đó"):
            journal.use_quick_fix(problem.id, day, None)


def test_quick_fix_alarm(journal: Journal, clock: FakeClock) -> None:
    problem = journal.create_problem("x")
    days = [journal.today() - timedelta(days=n) for n in (90, 60, 35, 20)]
    uses = [journal.use_quick_fix(problem.id, day, 1) for day in days]
    assert journal.problem(problem.id).alarm.more_often
    journal.delete_quick_fix(uses[3].id)
    assert not journal.problem(problem.id).alarm.ringing


def test_notes(journal: Journal) -> None:
    mine, other = journal.create_problem("x"), journal.create_problem("y")
    change = journal.start_change(mine.id, PLAN)
    first = journal.write_note(NoteDraft("Độ trễ kéo dài", 6, mine.id, change.id))
    second = journal.write_note(NoteDraft("Nút thắt", 8))
    assert journal.notes() == [second, first]
    assert journal.notes("do tre") == [first]
    assert journal.notes(lesson=8) == [second]
    assert journal.notes("do tre", 8) == []
    assert journal.problem(mine.id).notes == (first,)
    with pytest.raises(RuleViolationError, match="cùng một vấn đề"):
        journal.write_note(NoteDraft("x", None, other.id, change.id))
    updated = journal.rewrite_note(first.id, "Mới", None)
    assert (updated.body, updated.lesson, updated.created_at) == ("Mới", None, first.created_at)
    assert updated.updated_at > first.updated_at
    assert journal.note(first.id) == updated
    journal.delete_note(first.id)
    with pytest.raises(NotFoundError):
        journal.note(first.id)


def test_the_last_one_to_save_does_not_erase_the_other(journal: Journal) -> None:
    opened = journal.write_note(NoteDraft("bản đầu", title="Nợ"))
    journal.rewrite_note(opened.id, "sửa trên điện thoại", None, seen=opened.updated_at)
    with pytest.raises(EditedElsewhereError):
        journal.rewrite_note(opened.id, "sửa trên laptop", None, seen=opened.updated_at)
    assert journal.note(opened.id).body == "sửa trên điện thoại"
    # Bản kia thành một ghi chú riêng, nên cần một cái tên chưa ai dùng.
    assert [journal.free_name(name) for name in ("Nợ", " nợ ", "Thẻ", "")] == [
        "Nợ (2)",
        "nợ (2)",
        "Thẻ",
        "",
    ]


def fill(journal: Journal, clock: FakeClock) -> Snapshot:
    problem = journal.create_problem("Hết tiền", happened_now=True)
    journal.set_purpose(problem.id, "Ngủ ngon\nhơn")
    change = journal.start_change(problem.id, ChangePlan("a", Level.RULE, 3, True, "b", "c", "d"))
    journal.check_in(change.id, change.started_on, True)
    journal.use_quick_fix(problem.id, change.started_on, 500)
    journal.write_note(NoteDraft("**đậm**", 1, problem.id, change.id))
    clock.skip(3)
    journal.review_change(change.id, Outcome.WORKED, "được")
    journal.close_problem(problem.id)
    return journal.export()


def test_export_then_import_gives_the_same_data(
    journal: Journal, clock: FakeClock, tmp_path: Path
) -> None:
    data = fill(journal, clock)
    fresh = build_journal(tmp_path / "other.db")
    fresh.restore(data)
    assert fresh.export() == data
    with pytest.raises(RuleViolationError, match="đang trống"):
        fresh.restore(data)
    assert fresh.export() == data


@pytest.mark.parametrize("year", [1, 1969, 9001, 9999])
def test_import_rejects_absurd_times(journal: Journal, year: int) -> None:
    bad = Snapshot(problems=(Problem("p", "x", datetime(year, 6, 1, tzinfo=UTC)),))
    with pytest.raises(RuleViolationError, match="thời điểm vô lý"):
        journal.restore(bad)


def test_every_level_and_outcome_survives_storage(journal: Journal) -> None:
    problem = journal.create_problem("x")
    day = date(2026, 1, 1)
    items = [
        Intervention(f"i{level}{outcome}", problem.id, level, day, day + timedelta(1), outcome)
        for level in Level
        for outcome in Outcome
    ]
    with journal.store.transaction() as tx:
        for item in items:
            tx.add(item)
        assert tx.all(Intervention) == items
