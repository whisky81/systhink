from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from systhink.domain.errors import RuleViolationError
from systhink.domain.intervention import Intervention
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


def close(problem: Problem, interventions: Sequence[Intervention], now: datetime) -> Problem:
    """Đóng lúc nào cũng được, kể cả khi chưa hiểu vì sao: bỏ cuộc cũng là quyền của người dùng."""
    if problem.closed_at is not None:
        raise RuleViolationError("Vấn đề này đã đóng rồi.")
    if any(i.running for i in interventions):
        raise RuleViolationError(
            "Bạn đang thử dở một thay đổi. Chấm hoặc dừng nó trước, rồi hãy đóng."
        )
    return replace(problem, closed_at=now)
