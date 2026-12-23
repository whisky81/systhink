"""Tính tọa độ biểu đồ mô phỏng. Trang chỉ việc in ra SVG."""

from collections.abc import Sequence
from dataclasses import dataclass

from systhink.domain.simulation import Comparison

WIDTH, HEIGHT = 720, 300
LEFT, RIGHT, TOP, BOTTOM = 84, 20, 16, 34
MAX_LABELS = 7


@dataclass(frozen=True, slots=True)
class Tick:
    at: float
    label: str


@dataclass(frozen=True, slots=True)
class Month:
    number: int
    x: float
    unchanged: int
    changed: int
    y_unchanged: float
    y_changed: float


@dataclass(frozen=True, slots=True)
class Chart:
    months: tuple[Month, ...]
    y_ticks: tuple[Tick, ...]
    x_ticks: tuple[Tick, ...]
    zero: float
    band: float

    @property
    def unchanged(self) -> str:
        return " ".join(f"{m.x},{m.y_unchanged}" for m in self.months)

    @property
    def changed(self) -> str:
        return " ".join(f"{m.x},{m.y_changed}" for m in self.months)


def money(amount: int) -> str:
    return f"{amount:,}".replace(",", ".").replace("-", "−")


def short(amount: int) -> str:
    for size, unit in ((10**9, " tỷ"), (10**6, " tr"), (10**3, " k")):
        if abs(amount) >= size and abs(amount) >= 10_000:  # noqa: PLR2004
            return f"{amount / size:g}".replace(".", ",").replace("-", "−") + unit
    return money(amount)


def step_for(span: int, most: int = 5) -> int:
    """Bước chia tròn trịa (1, 2 hoặc 5 nhân lũy thừa của 10) để có tối đa `most` khoảng."""
    size = 1
    while True:
        for factor in (1, 2, 5):
            if size * factor * most >= span:
                return size * factor
        size *= 10


def draw(result: Comparison) -> Chart:
    values = (*result.unchanged, *result.changed, 0)
    step = step_for(max(1, max(values) - min(values)))
    low, high = min(values) // step * step, max(1, -(-max(values) // step)) * step
    plot_height, plot_width = HEIGHT - TOP - BOTTOM, WIDTH - LEFT - RIGHT
    last = len(result.changed) - 1

    def y(value: int) -> float:
        return round(TOP + plot_height * (high - value) / (high - low), 1)

    def x(month: int) -> float:
        return round(LEFT + plot_width * month / last, 1)

    every = step_for(last, MAX_LABELS)
    return Chart(
        months=tuple(
            Month(number, x(number), before, after, y(before), y(after))
            for number, (before, after) in enumerate(
                zip(result.unchanged, result.changed, strict=True)
            )
        ),
        y_ticks=tuple(Tick(y(value), short(value)) for value in range(low, high + 1, step)),
        x_ticks=tuple(Tick(x(month), str(month)) for month in range(0, last + 1, every)),
        zero=y(0),
        band=round(plot_width / last, 1),
    )


def crossing(result: Comparison) -> int | None:
    """Tháng đầu tiên mà thay đổi bắt đầu cho kết quả cao hơn, và cao hơn mãi từ đó."""
    better: Sequence[bool] = [a > b for a, b in zip(result.changed, result.unchanged, strict=True)]
    month = len(better)
    while month and better[month - 1]:
        month -= 1
    return month if month < len(better) else None
