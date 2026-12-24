import pytest
from hypothesis import given
from hypothesis import strategies as st

from systhink.domain.simulation import Comparison
from systhink.web.chart import BOTTOM, HEIGHT, LEFT, TOP, crossing, draw, short, step_for
from systhink.words import number

LEVELS = st.lists(
    st.tuples(st.integers(-(10**15), 10**15), st.integers(-(10**15), 10**15)),
    min_size=2,
    max_size=121,
)


@given(LEVELS)
def test_every_point_stays_inside_the_plot(pairs: list[tuple[int, int]]) -> None:
    chart = draw(Comparison(tuple(a for a, _ in pairs), tuple(b for _, b in pairs)))
    ys = [y for m in chart.months for y in (m.y_unchanged, m.y_changed)] + [chart.zero]
    assert all(TOP <= y <= HEIGHT - BOTTOM for y in ys)
    assert chart.months[0].x == LEFT
    assert [m.x for m in chart.months] == sorted({m.x for m in chart.months})
    assert 2 <= len(chart.y_ticks) <= 7
    assert len(chart.x_ticks) <= 8
    assert chart.zero in [tick.at for tick in chart.y_ticks]


def test_higher_is_drawn_higher() -> None:
    chart = draw(Comparison((0, 0), (0, 10)))
    assert [t.label for t in chart.y_ticks] == ["0", "2", "4", "6", "8", "10"]
    assert (chart.months[1].y_changed, chart.months[1].y_unchanged) == (TOP, HEIGHT - BOTTOM)
    assert chart.changed == "84.0,266.0 700.0,16.0"
    assert chart.unchanged == "84.0,266.0 700.0,266.0"


@pytest.mark.parametrize(
    ("amount", "full", "brief"),
    [
        (0, "0", "0"),
        (-1500, "−1.500", "−1.500"),
        (10_000, "10.000", "10 k"),
        (-2_500_000, "−2.500.000", "−2,5 tr"),
        (3 * 10**9, "3.000.000.000", "3 tỷ"),
    ],
)
def test_money_is_written_the_vietnamese_way(amount: int, full: str, brief: str) -> None:
    assert (number(amount), short(amount)) == (full, brief)


@pytest.mark.parametrize(
    ("span", "step"), [(1, 1), (5, 1), (6, 2), (25, 5), (26, 10), (7200, 2000)]
)
def test_steps_are_round(span: int, step: int) -> None:
    assert step_for(span) == step


@pytest.mark.parametrize(
    ("unchanged", "changed", "month"),
    [
        ((0, 0, 0), (0, 0, 0), None),
        ((0, 0, 0), (0, 1, 1), 1),
        ((0, 0, 0), (0, 1, 0), None),
        ((0, 0, 0, 0), (0, 1, -1, 1), 3),
    ],
)
def test_when_the_change_starts_to_pay(
    unchanged: tuple[int, ...], changed: tuple[int, ...], month: int | None
) -> None:
    assert crossing(Comparison(unchanged, changed)) == month
