from dataclasses import replace
from typing import Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from systhink.domain.errors import RuleViolationError
from systhink.domain.simulation import MAX_MONEY, TOM, Scenario, compare, simulate

PLAIN = Scenario(months=3, start=100, income=50, spending=20)
AMOUNTS = st.integers(0, 10**7)
SCENARIOS = st.builds(
    Scenario,
    months=st.integers(1, 120),
    start=AMOUNTS,
    income=AMOUNTS,
    spending=AMOUNTS,
    later_income=st.none() | AMOUNTS,
    later_from=st.integers(1, 130),
    drift=st.integers(0, 100),
    interest=st.integers(0, 100),
    transfer=AMOUNTS,
    transfer_from=st.integers(1, 130),
)


def test_tom_of_lesson_14() -> None:
    """Chi tiêu đuổi kịp thu nhập thì tăng lương cũng như không. Đổi thứ tự dòng tiền thì khác."""
    result = compare(TOM)
    assert result.unchanged == (0, 240, 192, 114, 60, 30, 14, 5, 2, 0, 0, 0, 0)
    assert result.changed == tuple(600 * month for month in range(13))


def test_income_changes_on_its_month() -> None:
    assert simulate(PLAIN) == (100, 130, 160, 190)
    assert simulate(replace(PLAIN, later_income=60, later_from=3)) == (100, 130, 160, 200)
    assert simulate(replace(PLAIN, later_income=0, later_from=1)) == (100, 80, 60, 40)


def test_interest_grows_only_what_was_set_aside() -> None:
    """12 phần trăm mỗi năm là 1 phần trăm mỗi tháng, tính trên số dư đầu tháng."""
    rich = Scenario(
        months=3, start=0, income=1000, spending=0, interest=12, transfer=1000, transfer_from=1
    )
    assert simulate(rich) == (0, 1000, 2010, 3030)
    assert simulate(replace(rich, transfer_from=2)) == (0, 1000, 2000, 3010)
    assert compare(rich).unchanged == (0, 1000, 2000, 3000)


def test_spending_also_drifts_down() -> None:
    assert simulate(Scenario(months=3, start=0, income=100, spending=200, drift=50)) == (
        0,
        -50,
        -75,
        -87,
    )


def test_cannot_set_aside_money_that_is_not_there() -> None:
    broke = Scenario(months=2, start=0, income=10, spending=10, interest=100, transfer=1200)
    assert simulate(broke) == (0, 0, 0)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"months": 0}, "Số tháng"),
        ({"months": 121}, "Số tháng"),
        ({"start": -1}, "Số tiền"),
        ({"income": MAX_MONEY + 1}, "Số tiền"),
        ({"spending": -1}, "Số tiền"),
        ({"later_income": -1}, "Số tiền"),
        ({"transfer": -1}, "Số tiền"),
        ({"drift": -1}, "đuổi theo"),
        ({"drift": 101}, "đuổi theo"),
        ({"interest": -1}, "Lãi"),
        ({"interest": 101}, "Lãi"),
        ({"later_from": 0}, "Tháng bắt đầu"),
        ({"transfer_from": 0}, "Tháng bắt đầu"),
    ],
)
def test_impossible_scenarios(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(RuleViolationError, match=reason):
        replace(PLAIN, **change)


def test_limits_are_allowed() -> None:
    replace(PLAIN, months=120, start=MAX_MONEY, drift=100, interest=100)
    replace(PLAIN, months=1, start=0, drift=0, interest=0, transfer_from=1, later_from=1)


@given(SCENARIOS)
@example(Scenario(months=120, start=0, income=5, spending=3))
def test_without_drift_or_interest_money_is_conserved(scenario: Scenario) -> None:
    calm = replace(scenario, drift=0, interest=0)
    incomes = [
        calm.income if calm.later_income is None or month < calm.later_from else calm.later_income
        for month in range(1, calm.months + 1)
    ]
    assert simulate(calm)[-1] == calm.start + sum(incomes) - calm.spending * calm.months
    # Chỉ chuyển tiền từ túi này sang túi kia thì không làm ra tiền.
    assert compare(calm).changed == compare(calm).unchanged


@given(SCENARIOS)
def test_setting_money_aside_changes_nothing_before_it_starts(scenario: Scenario) -> None:
    result = compare(scenario)
    assert len(result.changed) == len(result.unchanged) == scenario.months + 1
    start = scenario.transfer_from
    assert result.changed[:start] == result.unchanged[:start]


@given(SCENARIOS)
def test_more_interest_never_leaves_less(scenario: Scenario) -> None:
    without = simulate(replace(scenario, interest=0))
    assert all(a >= b for a, b in zip(simulate(scenario), without, strict=True))
