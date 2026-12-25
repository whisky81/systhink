"""R5: cách sửa nhanh phải dùng ngày càng dày hoặc càng nhiều thì nó đã thành vấn đề (bài 12)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from systhink.domain.errors import RuleViolationError

# Ba lần thì mới có hai khoảng cách, và hai khoảng ngắn dần thường chỉ là tình cờ.
USES_TO_COMPARE = 4
MAX_AMOUNT = 10**15


@dataclass(frozen=True, slots=True)
class QuickFixUse:
    id: str
    problem_id: str
    used_on: date
    amount: int | None = None

    def __post_init__(self) -> None:
        if self.amount is not None and not 0 <= self.amount <= MAX_AMOUNT:
            raise RuleViolationError("Lượng phải từ 0 tới một triệu tỷ.")


@dataclass(frozen=True, slots=True)
class QuickFixAlarm:
    more_often: bool
    larger: bool

    @property
    def ringing(self) -> bool:
        return self.more_often or self.larger


def check_quick_fix(uses: Sequence[QuickFixUse]) -> QuickFixAlarm:
    """So bốn lần gần nhất: lần sau có tới sớm hơn, hoặc nhiều hơn lần trước không.

    Các lần cùng ngày giữ nguyên thứ tự được đưa vào.
    """
    recent = sorted(uses, key=lambda use: use.used_on)[-USES_TO_COMPARE:]
    if len(recent) < USES_TO_COMPARE:
        return QuickFixAlarm(more_often=False, larger=False)
    gaps = [later.used_on - use.used_on for use, later in pairwise(recent)]
    amounts = [use.amount for use in recent if use.amount is not None]
    return QuickFixAlarm(
        more_often=all(later < gap for gap, later in pairwise(gaps)),
        larger=len(amounts) == len(recent) and all(a < b for a, b in pairwise(amounts)),
    )
