from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Intervention
from systhink.domain.pattern import Event, check_pattern
from systhink.domain.text import clean_title


@dataclass(frozen=True, slots=True)
class Problem:
    """Một vấn đề cứ quay lại mà người dùng muốn hiểu."""

    id: str
    title: str
    created_at: datetime
    purpose: str = ""
    closed_at: datetime | None = None


def new_problem(problem_id: str, raw_title: str, now: datetime) -> Problem:
    if now.tzinfo is None:
        raise ValueError("Thời điểm phải có múi giờ.")
    return Problem(id=problem_id, title=clean_title(raw_title), created_at=now)


def close(
    problem: Problem, events: Sequence[Event], interventions: Sequence[Intervention], now: datetime
) -> Problem:
    """R1: đã thành khuôn mẫu thì phải nhìn điều xảy ra ngay trước mỗi lần rồi mới được đóng."""
    if problem.closed_at is not None:
        raise RuleViolationError("Vấn đề này đã đóng rồi.")
    if any(i.running for i in interventions):
        raise RuleViolationError("Còn một thay đổi đang chạy. Đánh giá hoặc bỏ nó trước khi đóng.")
    if not check_pattern(events).can_close:
        raise RuleViolationError(
            "Vấn đề này đã lặp lại. Hãy ghi điều gì xảy ra ngay trước mỗi lần rồi mới đóng."
        )
    return replace(problem, closed_at=now)
