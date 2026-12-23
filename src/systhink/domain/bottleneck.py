"""R6: bước chậm nhất quyết định tốc độ của cả quy trình (bài 08)."""

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from systhink.domain.errors import RuleViolationError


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
