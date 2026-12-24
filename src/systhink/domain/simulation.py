"""Mức nước theo tháng: hai vòng lặp của bài 04, 05 chạy trên cùng một trữ lượng.

Mọi con số là số nguyên. Số thực cho kết quả lệch nhau ở chữ số cuối giữa các máy.
"""

from dataclasses import dataclass, replace

from systhink.domain.errors import RuleViolationError

MAX_MONTHS = 120
MAX_MONEY = 10**12
MAX_INTEREST = 100


@dataclass(frozen=True, slots=True)
class Scenario:
    months: int
    start: int
    income: int
    spending: int
    # Thu nhập đổi thành later_income kể từ tháng later_from, ví dụ khi được tăng lương.
    later_income: int | None = None
    later_from: int = 1
    # Mỗi tháng, chi tiêu tiến bao nhiêu phần trăm về phía số tiền nhận được. Đây là vòng cân bằng.
    drift: int = 0
    # Lãi phần trăm mỗi năm trên phần đã cất riêng. Đây là vòng củng cố.
    interest: int = 0
    # Thay đổi muốn thử: cất riêng ngay ngày nhận lương, trước khi kịp tiêu.
    transfer: int = 0
    transfer_from: int = 1

    def __post_init__(self) -> None:
        if not 1 <= self.months <= MAX_MONTHS:
            raise RuleViolationError("Số tháng phải từ 1 tới {most}.", most=MAX_MONTHS)
        money = (self.start, self.income, self.spending, self.later_income or 0, self.transfer)
        if not all(0 <= amount <= MAX_MONEY for amount in money):
            raise RuleViolationError("Số tiền không được âm hoặc quá lớn.")
        if not 0 <= self.drift <= 100:  # noqa: PLR2004
            raise RuleViolationError("Mức chi tiêu đuổi theo phải từ 0 tới 100 phần trăm.")
        if not 0 <= self.interest <= MAX_INTEREST:
            raise RuleViolationError(
                "Lãi phải từ 0 tới {most} phần trăm mỗi năm.", most=MAX_INTEREST
            )
        if min(self.later_from, self.transfer_from) < 1:
            raise RuleViolationError("Tháng bắt đầu phải từ 1 trở đi.")


@dataclass(frozen=True, slots=True)
class Comparison:
    """Mỗi dãy bắt đầu bằng mức hiện tại, rồi tới mức cuối từng tháng."""

    unchanged: tuple[int, ...]
    changed: tuple[int, ...]


def _share(amount: int, percent: int) -> int:
    """Làm tròn ra xa số 0, để phần lẻ cuối cùng cũng bị tiêu hết thay vì kẹt lại mãi."""
    size = -(-abs(amount) * percent // 100)
    return size if amount > 0 else -size


def simulate(scenario: Scenario) -> tuple[int, ...]:
    saved, spendable, spending = 0, scenario.start, scenario.spending
    levels = [scenario.start]
    for month in range(1, scenario.months + 1):
        income = scenario.income
        if scenario.later_income is not None and month >= scenario.later_from:
            income = scenario.later_income
        transfer = scenario.transfer if month >= scenario.transfer_from else 0
        # Không cất riêng được số tiền mình không có.
        transfer = min(transfer, max(0, spendable + income))
        saved += saved * scenario.interest // 1200 + transfer
        # Nếp chi tiêu trôi về bằng số tiền nhận được, và phần còn dư cũng bị tiêu dần.
        spending += _share(income - transfer - spending, scenario.drift)
        extra = _share(max(spendable, 0), scenario.drift)
        spendable += income - transfer - spending - extra
        levels.append(saved + spendable)
    return tuple(levels)


def compare(scenario: Scenario) -> Comparison:
    return Comparison(simulate(replace(scenario, transfer=0)), simulate(scenario))


# Tom của bài 14: lương từ 3.000 lên 3.600, và chi tiêu lặng lẽ đuổi theo.
TOM = Scenario(
    months=12, start=0, income=3000, spending=3000, later_income=3600, drift=60, transfer=600
)
