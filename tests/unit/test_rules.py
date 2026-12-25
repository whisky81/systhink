from datetime import date, timedelta
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from systhink.domain.bottleneck import Step, find_bottleneck
from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import (
    CheckIn,
    Intervention,
    Level,
    LevelAdvice,
    Outcome,
    advise_level,
    check_in,
    restart,
    review,
    start,
)
from systhink.domain.pattern import Spell, before_and_since
from systhink.domain.quick_fix import MAX_AMOUNT, QuickFixAlarm, QuickFixUse, check_quick_fix

DAY = date(2026, 1, 1)


def change(
    level: Level = Level.AMOUNT, outcome: Outcome | None = None, problem: str = "p1"
) -> Intervention:
    return Intervention("i", problem, level, DAY, DAY + timedelta(days=14), outcome)


# So trước với sau


@pytest.mark.parametrize(
    ("seen", "known_from", "today", "before", "since"),
    [
        # Bắt đầu thử vào ngày 20, và ngày đó thuộc quãng trước. Hai quãng dài bằng nhau.
        ([6, 7, 20, 21, 34, 35], 0, 34, Spell(14, 2), Spell(14, 2)),
        # Ghi được một tuần trước khi thử thì so được. Ít hơn thì chưa.
        ([13, 14, 22], 13, 34, Spell(7, 1), Spell(14, 1)),
        ([14, 15, 22], 14, 34, None, Spell(14, 1)),
        # Mới thử ba ngày thì chỉ cần ba ngày trước đó.
        ([18, 19, 23], 17, 23, Spell(3, 2), Spell(3, 1)),
        ([19, 23], 18, 23, None, Spell(3, 1)),
        # Vừa bắt đầu hôm nay, hoặc chưa ghi gì trước đó, thì chưa có gì để so.
        ([20], 0, 20, None, Spell(0, 0)),
        ([20], 20, 34, None, Spell(14, 0)),
    ],
)
def test_before_and_since_a_change(
    seen: list[int], known_from: int, today: int, before: Spell | None, since: Spell
) -> None:
    days = [DAY + timedelta(days=n) for n in seen]
    known, started, now = (DAY + timedelta(days=n) for n in (known_from, 20, today))
    assert before_and_since(days, known, started, now) == (before, since)


# R3


def test_review_waits_for_the_delay() -> None:
    running = change()
    with pytest.raises(RuleViolationError) as error:
        review(running, Outcome.FAILED, running.review_on - timedelta(days=1))
    assert str(error.value) == (
        "Chưa hết độ trễ. Đến 2026-01-15 mới đánh giá được, giờ chỉ ghi là có làm hay không."
    )
    assert review(running, Outcome.WORKED, running.review_on).outcome is Outcome.WORKED


def test_judging_late_moves_the_date_to_that_day() -> None:
    """Chuyện xảy ra trước lúc chấm thì người chấm đã biết rồi, nên không phải là nó quay lại."""
    late = change().review_on + timedelta(days=3)
    assert review(change(), Outcome.WORKED, late).review_on == late
    assert review(change(), Outcome.ABANDONED, late).review_on == change().review_on


def test_a_change_never_done_starts_again_with_the_same_length() -> None:
    later = DAY + timedelta(days=20)
    again = restart(change(), later)
    assert again == Intervention("i", "p1", Level.AMOUNT, later, later + timedelta(days=14))
    with pytest.raises(RuleViolationError, match=r"^Thay đổi này đã kết thúc\.$"):
        restart(change(outcome=Outcome.FAILED), later)


def test_review_happens_once() -> None:
    with pytest.raises(RuleViolationError, match=r"^Thay đổi này đã được đánh giá\.$"):
        review(change(outcome=Outcome.FAILED), Outcome.WORKED, DAY + timedelta(days=99))


def test_review_date_must_be_after_start() -> None:
    with pytest.raises(RuleViolationError, match=r"^Ngày đánh giá phải sau ngày bắt đầu\.$"):
        Intervention("i", "p1", Level.HABIT, DAY, DAY)


def test_abandoning_is_always_allowed_but_is_not_a_failure() -> None:
    dropped = review(change(), Outcome.ABANDONED, DAY, "không hợp")
    assert dropped.outcome is Outcome.ABANDONED
    assert dropped.learned == "không hợp"
    assert not dropped.running
    assert advise_level([dropped, dropped]).minimum is Level.AMOUNT


def test_check_in_only_on_days_that_happened() -> None:
    today = DAY + timedelta(days=3)
    assert check_in("c", change(), DAY, True, today) == CheckIn("c", "i", DAY, True)
    assert check_in("c", change(), today, False, today) == CheckIn("c", "i", today, False)
    for day in (DAY - timedelta(days=1), today + timedelta(days=1)):
        with pytest.raises(RuleViolationError, match=r"^Chỉ ghi được cho những ngày từ lúc"):
            check_in("c", change(), day, True, today)
    with pytest.raises(RuleViolationError, match=r"^Thay đổi này đã kết thúc\.$"):
        check_in("c", change(outcome=Outcome.WORKED), DAY, True, today)


# R4

FAILED, WORKED = Outcome.FAILED, Outcome.WORKED


@pytest.mark.parametrize(
    ("history", "expected"),
    [
        ([], LevelAdvice(Level.AMOUNT, False)),
        ([(1, FAILED)], LevelAdvice(Level.AMOUNT, False)),
        ([(1, FAILED), (1, WORKED)], LevelAdvice(Level.AMOUNT, False)),
        ([(1, FAILED), (2, FAILED)], LevelAdvice(Level.AMOUNT, False)),
        ([(1, FAILED), (1, FAILED)], LevelAdvice(Level.HABIT, False)),
        ([(1, FAILED), (2, WORKED), (1, FAILED)], LevelAdvice(Level.HABIT, False)),
        ([(3, FAILED), (3, FAILED)], LevelAdvice(Level.PURPOSE, False)),
        ([(4, FAILED), (4, FAILED)], LevelAdvice(Level.PURPOSE, True)),
    ],
)
def test_two_failures_move_up(history: list[tuple[int, Outcome]], expected: LevelAdvice) -> None:
    assert advise_level([change(Level(n), outcome) for n, outcome in history]) == expected


def test_cannot_restart_at_a_level_that_failed_twice() -> None:
    failed = [change(outcome=FAILED), change(outcome=FAILED)]
    with pytest.raises(
        RuleViolationError, match=r"^Bậc này đã hỏng hai lần\. Hãy chọn bậc mạnh hơn\.$"
    ):
        start(change(), failed)
    assert start(change(Level.HABIT), failed) == change(Level.HABIT)
    # Thất bại của vấn đề khác không tính.
    assert start(change(problem="p2"), failed) == change(problem="p2")


# R7


def test_one_running_change_per_problem() -> None:
    with pytest.raises(RuleViolationError, match=r"^Vấn đề này đang có một thay đổi chạy dở\."):
        start(change(), [change()])
    assert start(change(), [change(outcome=WORKED)])


def test_three_running_changes_at_most() -> None:
    running = [change(problem=f"khác {n}") for n in range(3)]
    assert start(change(), running[:2])
    with pytest.raises(RuleViolationError, match=r"^Đang có 3 thay đổi chạy dở\."):
        start(change(), running)


def test_new_change_has_no_outcome() -> None:
    with pytest.raises(RuleViolationError, match=r"^Thay đổi mới chưa thể có kết quả\.$"):
        start(change(outcome=WORKED), [])


# R5


@pytest.mark.parametrize(
    ("uses", "more_often", "larger"),
    [
        ([], False, False),
        ([(0, 100), (30, 200)], False, False),
        # Ba lần ngắn dần và nhiều dần vẫn có thể là tình cờ.
        ([(0, 100), (30, 150), (50, 200)], False, False),
        ([(0, 100), (30, 100), (60, 100), (90, 100)], False, False),
        ([(0, 100), (30, 100), (50, 100), (60, 100)], True, False),
        ([(0, 100), (30, 100), (50, 100), (70, 100)], False, False),
        ([(0, 100), (30, 150), (60, 200), (90, 250)], False, True),
        ([(0, 100), (30, 150), (60, 150), (90, 200)], False, False),
        ([(0, None), (30, 150), (60, 200), (90, 250)], False, False),
        ([(0, 100), (30, 150), (60, 200), (90, None)], False, False),
        # Chỉ bốn lần gần nhất được tính, và thứ tự nhập không quan trọng.
        ([(60, 100), (0, 500), (90, 150), (120, 200), (30, 50)], False, True),
    ],
)
def test_quick_fix(uses: list[tuple[int, int | None]], more_often: bool, larger: bool) -> None:
    alarm = check_quick_fix(
        [QuickFixUse(f"u{n}", "p1", DAY + timedelta(days=d), a) for n, (d, a) in enumerate(uses)]
    )
    assert alarm == QuickFixAlarm(more_often, larger)
    assert alarm.ringing is (more_often or larger)


@pytest.mark.parametrize("amount", [-1, MAX_AMOUNT + 1])
def test_quick_fix_amount_limits(amount: int) -> None:
    assert QuickFixUse("u", "p1", DAY, 0)
    assert QuickFixUse("u", "p1", DAY, MAX_AMOUNT)
    with pytest.raises(RuleViolationError, match=r"^Lượng phải từ 0 tới một triệu tỷ\.$"):
        QuickFixUse("u", "p1", DAY, amount)


# R6


def test_kitchen_of_lesson_08() -> None:
    kitchen = [Step(f"bước {n}", Fraction(rate)) for n, rate in enumerate((40, 40, 15, 40, 40))]
    result = find_bottleneck(kitchen)
    assert result.rate == 15
    assert result.steps == (kitchen[2],)


def test_anna_of_lesson_15() -> None:
    steps = [
        Step.taking("nhận yêu cầu", 1),
        Step.taking("thiết kế", 1),
        Step.taking("duyệt", 7),
        Step.taking("file hoàn thiện", 1),
    ]
    assert [step.name for step in find_bottleneck(steps).steps] == ["duyệt"]
    # Thiết kế nhanh gấp đôi không làm cả quy trình nhanh hơn.
    faster = [*steps[:1], Step.taking("thiết kế", Fraction(1, 2)), *steps[2:]]
    assert find_bottleneck(faster).rate == find_bottleneck(steps).rate


def test_bottleneck_reports_ties_and_rejects_nonsense() -> None:
    tied = [Step.taking("a", 3), Step("b", Fraction(1, 3)), Step("c", Fraction(1))]
    assert [step.name for step in find_bottleneck(tied).steps] == ["a", "b"]
    with pytest.raises(RuleViolationError, match=r"^Quy trình cần ít nhất một bước\.$"):
        find_bottleneck([])
    with pytest.raises(RuleViolationError, match=r"^Công suất của mỗi bước phải lớn hơn 0\.$"):
        Step("a", Fraction(0))
    with pytest.raises(RuleViolationError, match=r"^Thời gian của mỗi bước phải lớn hơn 0\.$"):
        Step.taking("a", 0)


@given(st.lists(st.integers(1, 50), min_size=1), st.data())
def test_speeding_up_other_steps_changes_nothing(rates: list[int], data: st.DataObject) -> None:
    steps = [Step(str(n), Fraction(rate)) for n, rate in enumerate(rates)]
    before = find_bottleneck(steps)
    others = [n for n, step in enumerate(steps) if step not in before.steps]
    if others:
        chosen = data.draw(st.sampled_from(others))
        steps[chosen] = Step(steps[chosen].name, steps[chosen].rate * 10)
        assert find_bottleneck(steps) == before
