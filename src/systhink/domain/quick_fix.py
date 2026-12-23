"""R5: cách sửa nhanh phải dùng ngày càng dày hoặc càng nhiều thì nó đã thành vấn đề (bài 12)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

USES_TO_COMPARE = 3


@dataclass(frozen=True, slots=True)
class QuickFixUse:
    used_on: date
    amount: int | None = None


@dataclass(frozen=True, slots=True)
class QuickFixAlarm:
    more_often: bool
    larger: bool

    @property
    def ringing(self) -> bool:
        return self.more_often or self.larger


def check_quick_fix(uses: Sequence[QuickFixUse]) -> QuickFixAlarm:
    """So ba lần gần nhất. Hai lần là chưa đủ để nói tới xu hướng.

    Các lần cùng ngày giữ nguyên thứ tự được đưa vào.
    """
    recent = sorted(uses, key=lambda use: use.used_on)[-USES_TO_COMPARE:]
    if len(recent) < USES_TO_COMPARE:
        return QuickFixAlarm(more_often=False, larger=False)
    first, second, third = recent
    more_often = third.used_on - second.used_on < second.used_on - first.used_on
    larger = (
        first.amount is not None
        and second.amount is not None
        and third.amount is not None
        and first.amount < second.amount < third.amount
    )
    return QuickFixAlarm(more_often, larger)
