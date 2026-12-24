"""R6: bước chậm nhất quyết định tốc độ của cả quy trình (bài 08)."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from systhink.domain.errors import RuleViolationError

MAX_STEPS = 50
# Giới hạn độ dài để không ai bắt app tính một số có triệu chữ số.
_NUMBER = re.compile(r"[0-9]{1,12}([.,][0-9]{1,6})?")


@dataclass(frozen=True, slots=True)
class Step:
    name: str
    # Phân số chính xác, vì so sánh số thực có thể làm hai bước hòa nhau thành lệch nhau.
    rate: Fraction

    def __post_init__(self) -> None:
        if self.rate <= 0:
            raise RuleViolationError("Công suất của mỗi bước phải lớn hơn 0.")

    @classmethod
    def taking(cls, name: str, duration: Fraction | int) -> "Step":
        """Dùng khi biết mỗi việc mất bao lâu thay vì làm được bao nhiêu."""
        if duration <= 0:
            raise RuleViolationError("Thời gian của mỗi bước phải lớn hơn 0.")
        return cls(name, 1 / Fraction(duration))


@dataclass(frozen=True, slots=True)
class Bottleneck:
    steps: tuple[Step, ...]
    rate: Fraction


def find_bottleneck(steps: Sequence[Step]) -> Bottleneck:
    if not steps:
        raise RuleViolationError("Quy trình cần ít nhất một bước.")
    slowest = min(step.rate for step in steps)
    return Bottleneck(tuple(step for step in steps if step.rate == slowest), slowest)


def parse_steps(text: str) -> tuple[Step, ...]:
    """Mỗi dòng là tên bước rồi tới công suất, như "Bếp nướng 15"."""
    steps = []
    for line in filter(None, map(str.strip, text.splitlines())):
        name, _, number = line.rpartition(" ")
        if not (_NUMBER.fullmatch(number) and name.strip(" :,")):
            raise RuleViolationError(
                "Không đọc được “{line}”. Hãy viết như: Nướng 15.", line=line[:60]
            )
        steps.append(Step(name.strip(" :,"), Fraction(number.replace(",", "."))))
    if len(steps) > MAX_STEPS:
        raise RuleViolationError("Tối đa {n} bước.", n=MAX_STEPS)
    return tuple(steps)
