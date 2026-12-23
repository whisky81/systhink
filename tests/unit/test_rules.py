from datetime import UTC, date, datetime, timedelta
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
    review,
    start,
)
from systhink.domain.pattern import Event, PatternCheck, check_pattern
from systhink.domain.quick_fix import MAX_AMOUNT, QuickFixAlarm, QuickFixUse, check_quick_fix
from systhink.domain.stock import levels

DAY = date(2026, 1, 1)
NOON = datetime(2026, 1, 1, 12, tzinfo=UTC)


def change(
    level: Level = Level.AMOUNT, outcome: Outcome | None = None, problem: str = "p1"
) -> Intervention:
    return Intervention("i", problem, level, DAY, DAY + timedelta(days=14), outcome)


# R1


def test_one_event_is_not_a_pattern() -> None:
    check = check_pattern([Event("e1", "p1", NOON)])
    assert check == PatternCheck(is_pattern=False, missing_just_before=())
    assert check.can_close


def test_second_event_asks_what_came_before_both() -> None:
    events = [
        Event("mới", "p1", NOON),
        Event("cũ", "p1", NOON - timedelta(days=30), just_before="  "),
    ]
    check = check_pattern(events)
    assert check.is_pattern
    assert check.missing_just_before == ("cũ", "mới")
    assert not check.can_close


def test_pattern_can_close_when_every_event_is_explained() -> None:
    check = check_pattern(
        [
            Event("a", "p1", NOON, just_before="lương về"),
            Event("b", "p1", NOON, just_before="lương về"),
        ]
    )
    assert check.is_pattern
    assert check.can_close


# R3


def test_review_waits_for_the_delay() -> None:
    running = change()
    with pytest.raises(RuleViolationError) as error:
        review(running, Outcome.FAILED, running.review_on - timedelta(days=1))
    assert str(error.value) == (
        "Chưa hết độ trễ. Đến 15/01/2026 mới đánh giá được, giờ chỉ ghi là có làm hay không."
    )
    assert review(running, Outcome.WORKED, running.review_on).outcome is Outcome.WORKED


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
        RuleViolationError, match=r"^Cấp độ này đã thất bại hai lần\. Hãy chọn cấp mạnh hơn\.$"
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
        ([(0, 100), (30, 100), (60, 100)], False, False),
        ([(0, 100), (30, 100), (50, 100)], True, False),
        ([(0, 100), (30, 150), (60, 200)], False, True),
        ([(0, 100), (30, 150), (60, 150)], False, False),
        ([(0, 100), (30, 100), (60, 150)], False, False),
        ([(0, None), (30, 150), (60, 200)], False, False),
        ([(0, 100), (30, None), (60, 200)], False, False),
        ([(0, 100), (30, 150), (60, None)], False, False),
        # Chỉ ba lần gần nhất được tính, và thứ tự nhập không quan trọng.
        ([(60, 100), (0, 500), (90, 150), (30, 50)], False, True),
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


# Trữ lượng


def test_tom_of_lesson_14() -> None:
    """Chi tiêu đuổi kịp thu nhập thì tăng lương cũng như không. Đổi thứ tự dòng tiền thì khác."""
    assert levels(0, [(3600, 3600)] * 12)[-1] == 0
    assert levels(0, [(3600, 3000)] * 12)[-1] == 7200


@given(st.integers(), st.lists(st.tuples(st.integers(0), st.integers(0))))
def test_nothing_appears_or_disappears(begin: int, flows: list[tuple[int, int]]) -> None:
    result = levels(begin, flows)
    assert len(result) == len(flows)
    final = result[-1] if result else begin
    assert final == begin + sum(i for i, _ in flows) - sum(o for _, o in flows)
