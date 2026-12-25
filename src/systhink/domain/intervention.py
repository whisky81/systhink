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
    # Bỏ giữa chừng. Không nói lên điều gì về cấp độ đó, nên không tính là thất bại.
    ABANDONED = "abandoned"


@dataclass(frozen=True, slots=True)
class Intervention:
    id: str
    problem_id: str
    level: Level
    started_on: date
    review_on: date
    outcome: Outcome | None = None
    action: str = ""
    # Bốn câu hỏi của bài 09, 10, 11 và 13.
    one_time: bool = False
    when: str = ""
    easier: str = ""
    slack: str = ""
    learned: str = ""

    @property
    def running(self) -> bool:
        return self.outcome is None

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
    if not new.running:
        raise RuleViolationError("Thay đổi mới chưa thể có kết quả.")
    active = [i for i in existing if i.running]
    if any(i.problem_id == new.problem_id for i in active):
        raise RuleViolationError(
            "Vấn đề này đang có một thay đổi chạy dở. "
            "Làm hai thứ cùng lúc thì không biết cái nào có tác dụng."
        )
    if len(active) >= MAX_ACTIVE:
        raise RuleViolationError(
            "Đang có {n} thay đổi chạy dở. Kết thúc một cái trước khi mở thêm.", n=MAX_ACTIVE
        )
    advice = advise_level([i for i in existing if i.problem_id == new.problem_id])
    if new.level < advice.minimum:
        raise RuleViolationError("Bậc này đã hỏng hai lần. Hãy chọn bậc mạnh hơn.")
    return new


def review(
    intervention: Intervention, outcome: Outcome, today: date, learned: str = ""
) -> Intervention:
    """R3: chưa tới ngày đánh giá thì chưa được chấm kết quả, nhưng bỏ thì lúc nào cũng được."""
    if not intervention.running:
        raise RuleViolationError("Thay đổi này đã được đánh giá.")
    if today < intervention.review_on and outcome is not Outcome.ABANDONED:
        raise RuleViolationError(
            "Chưa hết độ trễ. Đến {day} mới đánh giá được, giờ chỉ ghi là có làm hay không.",
            day=intervention.review_on,
        )
    # Từ đây ngày hẹn là ngày chấm thật. Chuyện xảy ra trước lúc chấm thì người chấm đã biết rồi.
    day = intervention.review_on if outcome is Outcome.ABANDONED else today
    return replace(intervention, outcome=outcome, learned=learned, review_on=day)


def restart(intervention: Intervention, today: date) -> Intervention:
    """Tới hẹn mà chưa làm thì chưa có gì để chấm, nên tính lại từ hôm nay."""
    if not intervention.running:
        raise RuleViolationError("Thay đổi này đã kết thúc.")
    length = intervention.review_on - intervention.started_on
    return replace(intervention, started_on=today, review_on=today + length)


@dataclass(frozen=True, slots=True)
class CheckIn:
    """Hôm đó có làm hay không. Đây là thứ duy nhất được ghi khi chưa hết độ trễ."""

    id: str
    intervention_id: str
    day: date
    done: bool


def check_in(
    check_in_id: str, intervention: Intervention, day: date, done: bool, today: date
) -> CheckIn:
    if not intervention.running:
        raise RuleViolationError("Thay đổi này đã kết thúc.")
    if not intervention.started_on <= day <= today:
        raise RuleViolationError("Chỉ ghi được cho những ngày từ lúc bắt đầu tới hôm nay.")
    return CheckIn(check_in_id, intervention.id, day, done)
