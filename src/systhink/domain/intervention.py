"""R3, R4, R7: khi nào được bắt đầu một thay đổi và khi nào được chấm nó (bài 06, 15, 17)."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from enum import IntEnum, StrEnum

from systhink.domain.errors import RuleViolationError

MAX_ACTIVE = 3
FAILURES_BEFORE_MOVING_UP = 2


class Level(IntEnum):
    """Bốn chỗ để tác động, từ yếu nhất đến mạnh nhất."""

    AMOUNT = 1
    HABIT = 2
    RULE = 3
    PURPOSE = 4


class Outcome(StrEnum):
    WORKED = "worked"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Intervention:
    id: str
    problem_id: str
    level: Level
    started_on: date
    review_on: date
    outcome: Outcome | None = None

    def __post_init__(self) -> None:
        if self.review_on <= self.started_on:
            raise RuleViolationError("Ngày đánh giá phải sau ngày bắt đầu.")


@dataclass(frozen=True, slots=True)
class LevelAdvice:
    minimum: Level
    rewrite_purpose: bool


def advise_level(history: Sequence[Intervention]) -> LevelAdvice:
    """R4. history là các thay đổi của cùng một vấn đề."""
    failures = Counter(i.level for i in history if i.outcome is Outcome.FAILED)
    exhausted = [level for level in Level if failures[level] >= FAILURES_BEFORE_MOVING_UP]
    if not exhausted:
        return LevelAdvice(Level.AMOUNT, rewrite_purpose=False)
    if exhausted[-1] is Level.PURPOSE:
        return LevelAdvice(Level.PURPOSE, rewrite_purpose=True)
    return LevelAdvice(Level(exhausted[-1] + 1), rewrite_purpose=False)


def start(new: Intervention, existing: Sequence[Intervention]) -> Intervention:
    """R4 và R7. existing là mọi thay đổi trong app."""
    if new.outcome is not None:
        raise RuleViolationError("Thay đổi mới chưa thể có kết quả.")
    active = [i for i in existing if i.outcome is None]
    if any(i.problem_id == new.problem_id for i in active):
        raise RuleViolationError(
            "Vấn đề này đang có một thay đổi chạy dở. "
            "Làm hai thứ cùng lúc thì không biết cái nào có tác dụng."
        )
    if len(active) >= MAX_ACTIVE:
        raise RuleViolationError(
            f"Đang có {MAX_ACTIVE} thay đổi chạy dở. Kết thúc một cái trước khi mở thêm."
        )
    advice = advise_level([i for i in existing if i.problem_id == new.problem_id])
    if new.level < advice.minimum:
        raise RuleViolationError("Cấp độ này đã thất bại hai lần. Hãy chọn cấp mạnh hơn.")
    return new


def review(intervention: Intervention, outcome: Outcome, today: date) -> Intervention:
    """R3: chưa tới ngày đánh giá thì chưa được chấm kết quả."""
    if intervention.outcome is not None:
        raise RuleViolationError("Thay đổi này đã được đánh giá.")
    if today < intervention.review_on:
        raise RuleViolationError(
            f"Chưa hết độ trễ. Đến {intervention.review_on:%d/%m/%Y} mới đánh giá được, "
            "giờ chỉ ghi là có làm hay không."
        )
    return replace(intervention, outcome=outcome)
